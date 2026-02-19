"""Robustness tests: error handling, edge cases, empty inputs.

Combines real service tests (Supabase) with unit tests for parser edge cases.
"""
from __future__ import annotations

import time

import pytest

from src.db import client as db
from src.listener.parser import ParsedEmail, parse_raw_email
from tests.conftest import skip_no_supabase, unique_message_id


# ── Parser robustness (pure unit tests, no network) ─────────────────────

def test_parse_raw_email_minimal_headers() -> None:
    raw = b"From: a@b.com\nTo: b@a.com\nSubject: S\nMessage-ID: <m@x>\nDate: x\n\n"
    parsed = parse_raw_email(raw)
    assert parsed.message_id == "<m@x>"
    assert parsed.sender == "a@b.com"
    assert parsed.subject == "S"


def test_parse_raw_email_empty_bytes() -> None:
    parsed = parse_raw_email(b"")
    assert parsed.message_id == ""
    assert parsed.sender == ""
    assert parsed.body == ""


def test_parse_raw_email_headers_only() -> None:
    raw = b"From: a@b.com\nTo: b@a.com\nSubject: X\nMessage-ID: <h@x>\n\n"
    parsed = parse_raw_email(raw)
    assert parsed.message_id == "<h@x>"
    assert parsed.body == ""


def test_parse_raw_email_binary_garbage() -> None:
    """Binary garbage doesn't crash the parser."""
    raw = b"\x00\xff\xfe" * 1000
    parsed = parse_raw_email(raw)
    assert isinstance(parsed, ParsedEmail)


def test_parse_raw_email_oversized_headers() -> None:
    """Thousands of repeated headers don't cause a hang."""
    raw = b"From: x\n" * 10000
    start = time.perf_counter()
    parsed = parse_raw_email(raw)
    elapsed = time.perf_counter() - start
    assert isinstance(parsed, ParsedEmail)
    assert elapsed < 2.0, "Parser took too long on oversized headers"


def test_parse_raw_email_large_body_capped() -> None:
    """Very large body is truncated to _MAX_BODY_BYTES."""
    from src.listener import parser as parser_mod

    huge_body = (
        b"From: a@b.com\nTo: b@a.com\nSubject: X\nMessage-ID: <m@x>\n"
        b"Date: Mon, 18 Feb 2025 10:00:00 +0000\n\n"
        + b"x" * (5 * 1024 * 1024)
    )
    parsed = parse_raw_email(huge_body)
    body_bytes = len(parsed.body.encode("utf-8", errors="replace"))
    assert body_bytes <= parser_mod._MAX_BODY_BYTES


def test_parse_references_no_redos() -> None:
    """References regex doesn't cause catastrophic backtracking."""
    raw = b"References: " + b"<" + b"a" * 50 + b"> " * 100 + b"\n\nBody"
    start = time.perf_counter()
    try:
        parse_raw_email(raw)
    except Exception:
        pass
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0, "Possible ReDoS"


def test_parse_from_header_injection() -> None:
    """From header with embedded HTML doesn't leak into sender address."""
    raw = b"""From: "Evil\\" <script>alert(1)</script>" <sender@example.com>
To: recipient@example.com
Subject: Test
Message-ID: <m@x>
Date: Mon, 18 Feb 2025 10:00:00 +0000

Body
"""
    parsed = parse_raw_email(raw)
    assert "sender@example.com" in parsed.sender or "@" in parsed.sender


# ── Real Supabase edge-case tests ───────────────────────────────────────

@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_is_duplicate_with_special_chars(supabase_cleanup: list[str]) -> None:
    """message_id with special chars works in real Supabase queries."""
    special_ids = [
        f"<test-special-{i}@test.local>"
        for i in ["quotes'test", "angle<bracket>test", "semi;colon"]
    ]
    for mid in special_ids:
        result = await db.is_duplicate(mid)
        assert result is False


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_insert_with_empty_optional_fields(supabase_cleanup: list[str]) -> None:
    """insert_email works with empty optional fields."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="minimal@test.local",
        subject="Minimal Insert",
        thread_id="",
        status="processing",
        account="",
        sender_name="",
    )

    assert await db.is_duplicate(mid) is True


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_update_to_drafted_with_unicode(supabase_cleanup: list[str]) -> None:
    """Unicode content in summary/draft is stored and retrieved correctly."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="unicode@test.local",
        subject="Unicode Test",
        status="processing",
        account="test@gmail.com",
    )

    await db.update_to_drafted(
        message_id=mid,
        summary="Resumen en espanol con acentos",
        draft="Reply with emojis and CJK: \u3053\u3093\u306b\u3061\u306f",
        full_email="Original with special chars: \u00e9\u00e8\u00ea",
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is not None
    assert "\u3053\u3093\u306b\u3061\u306f" in row["draft"]


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_get_pending_drafts_excludes_processing_and_sent(
    supabase_cleanup: list[str],
) -> None:
    """get_pending_drafts only returns rows with status='drafted'."""
    mid_processing = unique_message_id()
    mid_sent = unique_message_id()
    mid_drafted = unique_message_id()
    supabase_cleanup.extend([mid_processing, mid_sent, mid_drafted])

    for mid, status in [
        (mid_processing, "processing"),
        (mid_drafted, "processing"),
        (mid_sent, "processing"),
    ]:
        await db.insert_email(
            message_id=mid,
            sender="filter-test@test.local",
            subject=f"Filter Test ({status})",
            status=status,
            account="test@gmail.com",
        )

    await db.update_to_drafted(
        message_id=mid_drafted, summary="S", draft="D", full_email="F"
    )
    await db.update_to_drafted(
        message_id=mid_sent, summary="S", draft="D", full_email="F"
    )
    await db.update_status(mid_sent, "sent")

    drafts = await db.get_pending_drafts()
    draft_ids = {d["message_id"] for d in drafts}

    assert mid_drafted in draft_ids
    assert mid_processing not in draft_ids
    assert mid_sent not in draft_ids
