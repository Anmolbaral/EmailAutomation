"""DB client tests: real Supabase round-trips + unit tests for edge cases.

The integration tests insert real rows, verify reads, then clean up.
Unit tests cover edge-case logic that doesn't need a live database.
"""
from __future__ import annotations

import uuid

import pytest

from src.db import client as db
from tests.conftest import skip_no_supabase, unique_message_id


# ── Real Supabase integration tests ─────────────────────────────────────


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_insert_and_is_duplicate(supabase_cleanup: list[str]) -> None:
    """insert_email stores a row; is_duplicate finds it."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    assert await db.is_duplicate(mid) is False

    await db.insert_email(
        message_id=mid,
        sender="pytest@test.local",
        subject="Duplicate Check",
        thread_id=mid,
        status="processing",
        account="test@gmail.com",
        sender_name="Pytest",
    )

    assert await db.is_duplicate(mid) is True


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_insert_then_update_to_drafted(supabase_cleanup: list[str]) -> None:
    """Full lifecycle: insert → update_to_drafted → get_pending_drafts sees it."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="pytest@test.local",
        subject="Drafted Test",
        thread_id=mid,
        status="processing",
        account="test@gmail.com",
        sender_name="Pytest",
    )

    await db.update_to_drafted(
        message_id=mid,
        summary="Test summary",
        draft="Test draft body",
        full_email="Original email text",
        urgency="High",
        sender_name="Pytest",
    )

    drafts = await db.get_pending_drafts()
    found = [d for d in drafts if d["message_id"] == mid]
    assert len(found) == 1
    assert found[0]["status"] == "drafted" or found[0].get("summary") == "Test summary"
    assert found[0]["draft"] == "Test draft body"
    assert found[0]["urgency"] == "High"


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_get_draft_by_message_id_real(supabase_cleanup: list[str]) -> None:
    """get_draft_by_message_id returns the row when status=drafted."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="pytest@test.local",
        subject="Get Draft Test",
        status="processing",
        account="test@gmail.com",
    )
    await db.update_to_drafted(
        message_id=mid,
        summary="S",
        draft="D",
        full_email="F",
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is not None
    assert row["message_id"] == mid
    assert row["draft"] == "D"


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_get_draft_by_message_id_not_drafted(supabase_cleanup: list[str]) -> None:
    """get_draft_by_message_id returns None when status is not 'drafted'."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="pytest@test.local",
        subject="Still Processing",
        status="processing",
        account="test@gmail.com",
    )

    row = await db.get_draft_by_message_id(mid)
    assert row is None


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_update_status_to_sent(supabase_cleanup: list[str]) -> None:
    """update_status transitions drafted → sent, removing it from pending."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="pytest@test.local",
        subject="Status Test",
        status="processing",
        account="test@gmail.com",
    )
    await db.update_to_drafted(
        message_id=mid, summary="S", draft="D", full_email="F"
    )

    drafts_before = await db.get_pending_drafts()
    assert any(d["message_id"] == mid for d in drafts_before)

    await db.update_status(mid, "sent")

    drafts_after = await db.get_pending_drafts()
    assert not any(d["message_id"] == mid for d in drafts_after)


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_update_draft_changes_content(supabase_cleanup: list[str]) -> None:
    """update_draft modifies the draft and summary of an existing row."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="pytest@test.local",
        subject="Update Draft",
        status="processing",
        account="test@gmail.com",
    )
    await db.update_to_drafted(
        message_id=mid, summary="Old S", draft="Old D", full_email="F"
    )

    await db.update_draft(mid, "New draft", "New summary")

    row = await db.get_draft_by_message_id(mid)
    assert row is not None
    assert row["draft"] == "New draft"
    assert row["summary"] == "New summary"


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_config_set_get_delete() -> None:
    """Agent config: set → get → delete round-trip."""
    key = f"pytest_test_{uuid.uuid4().hex[:8]}"
    try:
        await db.set_config(key, "test_value_123")
        val = await db.get_config(key)
        assert val == "test_value_123"
    finally:
        await db.delete_config(key)

    val = await db.get_config(key)
    assert val is None


@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_get_config_missing_key() -> None:
    """get_config returns None for a key that doesn't exist."""
    val = await db.get_config(f"nonexistent_{uuid.uuid4().hex[:8]}")
    assert val is None


# ── Unit tests (no network) ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_is_duplicate_empty_message_id() -> None:
    """is_duplicate with empty string doesn't crash (mocked for edge case)."""
    from unittest.mock import MagicMock, patch

    mock_resp = MagicMock()
    mock_resp.data = []
    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.eq.return_value.execute.return_value = mock_resp

    with patch.object(db, "_get_client", return_value=mock_client):
        result = await db.is_duplicate("")
    assert result is False
