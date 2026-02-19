"""Unit tests for LLM prompts."""
from __future__ import annotations

from src.llm.prompts import (
    SYSTEM_PROMPT,
    build_user_prompt,
    build_regenerate_prompt,
)


def test_system_prompt_contains_json_format() -> None:
    """System prompt instructs JSON output."""
    assert "summary" in SYSTEM_PROMPT
    assert "draft_reply" in SYSTEM_PROMPT
    assert "JSON" in SYSTEM_PROMPT


def test_build_user_prompt_includes_all_fields() -> None:
    """User prompt includes sender, subject, and thread."""
    prompt = build_user_prompt(
        thread_text="Email body here",
        sender="sender@example.com",
        subject="Test Subject",
    )
    assert "sender@example.com" in prompt
    assert "Test Subject" in prompt
    assert "Email body here" in prompt
    assert "--- EMAIL THREAD ---" in prompt
    assert "Summarize and draft a reply" in prompt


def test_build_regenerate_prompt_includes_feedback() -> None:
    """Regenerate prompt includes previous draft and feedback."""
    prompt = build_regenerate_prompt(
        thread_text="Original thread",
        previous_draft="Old draft text",
        feedback="Make it shorter",
    )
    assert "Original thread" in prompt
    assert "Old draft text" in prompt
    assert "Make it shorter" in prompt
    assert "PREVIOUS DRAFT" in prompt
    assert "FEEDBACK FROM USER" in prompt
