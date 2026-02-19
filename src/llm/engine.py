from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from openai import AsyncOpenAI

from src.config import config
from src.llm.prompts import (
    SUMMARY_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_draft_user_prompt,
    build_regenerate_prompt,
    build_summary_user_prompt,
    build_user_prompt,
    get_draft_system_prompt,
)

logger = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None
_MODEL = "gpt-4o-mini"
_TEMPERATURE = 0.4
_MAX_PROMPT_CHARS = 100_000


def _truncate_if_needed(s: str) -> str:
    return s[:_MAX_PROMPT_CHARS] if len(s) > _MAX_PROMPT_CHARS else s


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=config.openai_api_key)
    return _client


@dataclass(frozen=True, slots=True)
class DraftResult:
    summary: str
    draft_reply: str


# ── Summary-only (called automatically on email receipt) ─────────────

async def generate_summary(
    thread_text: str, sender: str, subject: str,
) -> str:
    """Return a one-paragraph summary. No draft is generated."""
    thread_text = _truncate_if_needed(thread_text)
    user_msg = build_summary_user_prompt(thread_text, sender, subject)

    logger.info("Calling %s for summary …", _MODEL)
    resp = await _get_client().chat.completions.create(
        model=_MODEL,
        temperature=_TEMPERATURE,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
    )
    raw = resp.choices[0].message.content or "{}"
    data = json.loads(raw)
    summary = data.get("summary", "")
    logger.info("LLM returned summary (%d chars)", len(summary))
    return summary


# ── On-demand draft (called when user picks a tone) ──────────────────

async def generate_draft_with_tone(
    thread_text: str, sender: str, subject: str, tone: str,
) -> str:
    """Generate a reply draft using the specified tone. Returns draft text."""
    thread_text = _truncate_if_needed(thread_text)
    user_msg = build_draft_user_prompt(thread_text, sender, subject)
    system_prompt = get_draft_system_prompt(tone)

    logger.info("Calling %s for %s draft …", _MODEL, tone)
    resp = await _get_client().chat.completions.create(
        model=_MODEL,
        temperature=_TEMPERATURE,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_msg},
        ],
    )
    raw = resp.choices[0].message.content or "{}"
    data = json.loads(raw)
    draft = data.get("draft_reply", "")
    logger.info("LLM returned %s draft (%d chars)", tone, len(draft))
    return draft


# ── Legacy: combined summary+draft (kept for regenerate endpoint) ────

async def generate_draft(
    thread_text: str, sender: str, subject: str,
) -> DraftResult:
    thread_text = _truncate_if_needed(thread_text)
    user_msg = build_user_prompt(thread_text, sender, subject)
    return await _call_llm(user_msg)


async def regenerate_draft(
    thread_text: str, previous_draft: str, feedback: str,
) -> DraftResult:
    thread_text = _truncate_if_needed(thread_text)
    previous_draft = _truncate_if_needed(previous_draft)
    feedback = _truncate_if_needed(feedback)
    user_msg = build_regenerate_prompt(thread_text, previous_draft, feedback)
    return await _call_llm(user_msg)


async def _call_llm(user_message: str) -> DraftResult:
    logger.info("Calling %s …", _MODEL)
    resp = await _get_client().chat.completions.create(
        model=_MODEL,
        temperature=_TEMPERATURE,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
    )
    raw = resp.choices[0].message.content or "{}"
    data = json.loads(raw)
    result = DraftResult(
        summary=data.get("summary", ""),
        draft_reply=data.get("draft_reply", ""),
    )
    logger.info("LLM returned summary (%d chars), draft (%d chars)",
                len(result.summary), len(result.draft_reply))
    return result
