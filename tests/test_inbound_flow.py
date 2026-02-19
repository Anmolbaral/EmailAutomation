"""Inbound pipeline integration tests.

These test the real pipeline: email → DB insert → LLM draft → DB update,
using real Supabase and (optionally) real OpenAI.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.db import client as db
from src.listener.parser import ParsedEmail
from src.llm.engine import DraftResult
from tests.conftest import (
    skip_no_openai,
    skip_no_supabase,
    unique_message_id,
)


@pytest.mark.integration
@skip_no_supabase
@skip_no_openai
@pytest.mark.asyncio
async def test_full_inbound_pipeline_real(supabase_cleanup: list[str]) -> None:
    """Full pipeline: insert → real LLM draft → update_to_drafted → appears in pending."""
    from src.llm.engine import generate_draft

    mid = unique_message_id()
    supabase_cleanup.append(mid)

    assert await db.is_duplicate(mid) is False

    await db.insert_email(
        message_id=mid,
        sender="integration-test@example.com",
        subject="Integration: Full Pipeline Test",
        thread_id=mid,
        status="processing",
        account="test@gmail.com",
        sender_name="Integration Test",
    )

    result = await generate_draft(
        thread_text="Hi, could you send me the Q4 report by end of week?",
        sender="integration-test@example.com",
        subject="Integration: Full Pipeline Test",
    )

    assert isinstance(result, DraftResult)
    assert len(result.summary) > 0
    assert len(result.draft_reply) > 0

    await db.update_to_drafted(
        message_id=mid,
        summary=result.summary,
        draft=result.draft_reply,
        full_email="Hi, could you send me the Q4 report by end of week?",
        urgency="Low",
        sender_name="Integration Test",
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is not None
    assert row["message_id"] == mid
    assert row["draft"] == result.draft_reply
    assert row["summary"] == result.summary

    assert await db.is_duplicate(mid) is True


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_inbound_pipeline_dedup_prevents_reprocess(
    supabase_cleanup: list[str],
) -> None:
    """Second email with same message_id is detected as duplicate."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="test@example.com",
        subject="Dedup Test",
        status="processing",
        account="test@gmail.com",
    )

    assert await db.is_duplicate(mid) is True


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_inbound_pipeline_with_mocked_llm(supabase_cleanup: list[str]) -> None:
    """Pipeline with real DB but mocked LLM (for speed, or when no OpenAI key)."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="mock-llm@example.com",
        subject="Mocked LLM Pipeline Test",
        thread_id=mid,
        status="processing",
        account="test@gmail.com",
        sender_name="Mock",
    )

    mock_result = DraftResult(
        summary="Mocked summary for pipeline test",
        draft_reply="Mocked draft reply body",
    )

    with patch("src.llm.engine._call_llm", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = mock_result
        from src.llm.engine import generate_draft

        result = await generate_draft(
            thread_text="Test body",
            sender="mock-llm@example.com",
            subject="Mocked LLM Pipeline Test",
        )

    await db.update_to_drafted(
        message_id=mid,
        summary=result.summary,
        draft=result.draft_reply,
        full_email="Test body",
        urgency="Medium",
        sender_name="Mock",
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is not None
    assert row["summary"] == "Mocked summary for pipeline test"
    assert row["draft"] == "Mocked draft reply body"
    assert row["urgency"] == "Medium"


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_full_status_lifecycle(supabase_cleanup: list[str]) -> None:
    """processing → drafted → sent lifecycle via real DB."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="lifecycle@test.local",
        subject="Lifecycle Test",
        status="processing",
        account="test@gmail.com",
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is None, "processing status should not appear as draft"

    await db.update_to_drafted(
        message_id=mid, summary="S", draft="D", full_email="F"
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is not None, "drafted status should be findable"

    await db.update_status(mid, "sent")

    row = await db.get_draft_by_message_id(mid)
    assert row is None, "sent status should not appear as draft"
