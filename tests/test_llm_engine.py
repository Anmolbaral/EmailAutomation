"""LLM engine tests: real OpenAI round-trip + unit tests for parsing logic.

Integration tests send a real prompt to OpenAI and verify the JSON response.
Unit tests cover truncation and JSON parsing edge cases.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.llm.engine import (
    DraftResult,
    _MAX_PROMPT_CHARS,
    _truncate_if_needed,
    generate_draft,
    regenerate_draft,
)
from tests.conftest import skip_no_openai


# ── Real OpenAI integration tests ───────────────────────────────────────

@pytest.mark.integration
@skip_no_openai
@pytest.mark.asyncio
async def test_generate_draft_real_llm() -> None:
    """generate_draft returns a DraftResult with non-empty fields from real LLM."""
    result = await generate_draft(
        thread_text="Hi, can we schedule a meeting next Tuesday at 2pm?",
        sender="colleague@company.com",
        subject="Meeting Request",
    )

    assert isinstance(result, DraftResult)
    assert len(result.summary) > 0, "LLM returned empty summary"
    assert len(result.draft_reply) > 0, "LLM returned empty draft"


@pytest.mark.integration
@skip_no_openai
@pytest.mark.asyncio
async def test_regenerate_draft_real_llm() -> None:
    """regenerate_draft returns updated DraftResult from real LLM."""
    result = await regenerate_draft(
        thread_text="Hi, can we meet next week?",
        previous_draft="Sure, let's meet on Monday.",
        feedback="Make it more formal and suggest Tuesday instead.",
    )

    assert isinstance(result, DraftResult)
    assert len(result.summary) > 0
    assert len(result.draft_reply) > 0


@pytest.mark.integration
@skip_no_openai
@pytest.mark.asyncio
async def test_llm_json_response_has_required_keys() -> None:
    """LLM response JSON contains 'summary' and 'draft_reply' keys."""
    result = await generate_draft(
        thread_text="Please send the quarterly report by Friday.",
        sender="boss@company.com",
        subject="Quarterly Report",
    )
    assert hasattr(result, "summary")
    assert hasattr(result, "draft_reply")
    assert isinstance(result.summary, str)
    assert isinstance(result.draft_reply, str)


# ── Unit tests (no network) ─────────────────────────────────────────────

def test_truncate_if_needed_long_input() -> None:
    """Oversized input is truncated to _MAX_PROMPT_CHARS."""
    huge = "x" * (_MAX_PROMPT_CHARS + 10_000)
    assert len(_truncate_if_needed(huge)) == _MAX_PROMPT_CHARS


def test_truncate_if_needed_short_input() -> None:
    """Short input passes through unchanged."""
    small = "hello"
    assert _truncate_if_needed(small) == small


def test_truncate_if_needed_exact_boundary() -> None:
    """Input exactly at the limit passes through unchanged."""
    exact = "x" * _MAX_PROMPT_CHARS
    assert _truncate_if_needed(exact) == exact


@pytest.mark.asyncio
async def test_generate_draft_parses_json_response() -> None:
    """generate_draft correctly parses JSON from LLM response."""
    mock_response = MagicMock()
    mock_response.choices = [
        MagicMock(
            message=MagicMock(
                content='{"summary": "A meeting request.", "draft_reply": "Sure, let\'s meet!"}'
            )
        )
    ]

    with patch("src.llm.engine._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get.return_value = mock_client

        result = await generate_draft(
            thread_text="Can we meet?",
            sender="a@b.com",
            subject="Meeting",
        )

    assert isinstance(result, DraftResult)
    assert result.summary == "A meeting request."
    assert result.draft_reply == "Sure, let's meet!"


@pytest.mark.asyncio
async def test_generate_draft_handles_empty_json() -> None:
    """generate_draft returns empty strings when LLM returns empty JSON."""
    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content="{}"))]

    with patch("src.llm.engine._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get.return_value = mock_client

        result = await generate_draft(
            thread_text="Hello", sender="a@b.com", subject="Hi"
        )

    assert result.summary == ""
    assert result.draft_reply == ""


@pytest.mark.asyncio
async def test_generate_draft_handles_null_content() -> None:
    """generate_draft handles None content from LLM gracefully."""
    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content=None))]

    with patch("src.llm.engine._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get.return_value = mock_client

        result = await generate_draft(
            thread_text="Hello", sender="a@b.com", subject="Hi"
        )

    assert result.summary == ""
    assert result.draft_reply == ""


@pytest.mark.asyncio
async def test_regenerate_draft_includes_feedback_in_prompt() -> None:
    """regenerate_draft passes feedback string to the LLM prompt."""
    mock_response = MagicMock()
    mock_response.choices = [
        MagicMock(
            message=MagicMock(
                content='{"summary": "Updated.", "draft_reply": "Short."}'
            )
        )
    ]

    with patch("src.llm.engine._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get.return_value = mock_client

        await regenerate_draft(
            thread_text="Original",
            previous_draft="Long draft",
            feedback="Make it shorter",
        )

        call_args = mock_client.chat.completions.create.call_args
        user_msg = call_args.kwargs["messages"][1]["content"]
        assert "Make it shorter" in user_msg
