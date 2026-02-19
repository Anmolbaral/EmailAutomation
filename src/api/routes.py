from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from src.config import config
from src.db import client as db
from src.executor.smtp_sender import send_reply
from src.llm.engine import generate_draft_with_tone, regenerate_draft

logger = logging.getLogger(__name__)

router = APIRouter()

_VALID_TONES = {"friendly", "professional", "brief", "decline"}


@router.get("/emails")
async def list_emails() -> list[dict[str, Any]]:
    """Return summarized + drafted emails for PWA display."""
    rows = await db.get_actionable_emails()
    return [
        {
            "message_id": r.get("message_id", ""),
            "subject": r.get("subject", ""),
            "sender": r.get("sender", ""),
            "sender_name": r.get("sender_name") or r.get("sender", ""),
            "account": r.get("account", ""),
            "summary": r.get("summary", ""),
            "draft": r.get("draft") or None,
            "full_email": r.get("full_email", ""),
            "thread_context": r.get("thread_context", ""),
            "urgency": r.get("urgency", "Low"),
            "tone": r.get("tone") or None,
            "status": r.get("status", "summarized"),
        }
        for r in rows
    ]


@router.post("/generate_draft/{message_id}")
async def generate_draft_endpoint(
    message_id: str, body: dict[str, str],
) -> dict[str, Any]:
    """Generate a draft reply with the requested tone."""
    tone = body.get("tone", "professional")
    if tone not in _VALID_TONES:
        raise HTTPException(status_code=400, detail=f"Invalid tone. Must be one of: {_VALID_TONES}")

    row = await db.get_email_by_message_id(message_id)
    if not row:
        raise HTTPException(status_code=404, detail="Email not found")

    draft = await generate_draft_with_tone(
        thread_text=row.get("thread_context") or row.get("full_email", ""),
        sender=row.get("sender", ""),
        subject=row.get("subject", ""),
        tone=tone,
    )

    await db.update_to_drafted(message_id=message_id, draft=draft, tone=tone)
    logger.info("Generated %s draft for %s", tone, message_id)

    return {
        "message_id": message_id,
        "draft": draft,
        "tone": tone,
        "status": "drafted",
    }


@router.post("/clear_draft/{message_id}")
async def clear_draft_endpoint(message_id: str) -> dict[str, str]:
    """Clear draft and revert email to summarized state (for 'Try Again')."""
    row = await db.get_email_by_message_id(message_id)
    if not row:
        raise HTTPException(status_code=404, detail="Email not found")

    await db.clear_draft(message_id)
    return {"status": "summarized", "message_id": message_id}


@router.post("/seen/{message_id}")
async def mark_seen(message_id: str) -> dict[str, str]:
    """Dismiss an email from the inbox without sending a reply."""
    row = await db.get_email_by_message_id(message_id)
    if not row:
        raise HTTPException(status_code=404, detail="Email not found")
    await db.mark_as_seen(message_id)
    return {"status": "seen", "message_id": message_id}


@router.get("/emails/seen")
async def list_seen_emails() -> list[dict[str, Any]]:
    """Return previously dismissed (seen) emails."""
    rows = await db.get_seen_emails()
    return [
        {
            "message_id": r.get("message_id", ""),
            "subject": r.get("subject", ""),
            "sender": r.get("sender", ""),
            "sender_name": r.get("sender_name") or r.get("sender", ""),
            "account": r.get("account", ""),
            "summary": r.get("summary", ""),
            "urgency": r.get("urgency", "Low"),
        }
        for r in rows
    ]


@router.post("/unsee/{message_id}")
async def unsee_email(message_id: str) -> dict[str, str]:
    """Move a seen email back to the inbox."""
    await db.unsee_email(message_id)
    return {"status": "summarized", "message_id": message_id}


@router.post("/approve")
async def approve_draft(body: dict[str, str]) -> dict[str, str]:
    """Approve draft: send via SMTP and update status to sent."""
    message_id = body.get("message_id")
    if not message_id:
        raise HTTPException(status_code=400, detail="message_id required")

    row = await db.get_draft_by_message_id(message_id)
    if not row:
        raise HTTPException(status_code=404, detail="Draft not found")

    draft_body = body.get("draft") or row.get("draft", "")

    try:
        acct = config.get_account(row.get("account", "") or "")
    except ValueError:
        acct = config.gmail_accounts[0]
        logger.warning("Account %r not found, using %s", row.get("account"), acct.address)

    await send_reply(
        from_address=acct.address,
        from_password=acct.app_password,
        to=row["sender"],
        subject=row["subject"],
        body=draft_body,
        in_reply_to=message_id,
        references=message_id,
    )
    await db.update_status(message_id, "sent")
    logger.info("Sent approved reply for %s", message_id)
    return {"status": "sent", "message_id": message_id}


@router.post("/regenerate")
async def regenerate_draft_endpoint(body: dict[str, str]) -> dict[str, Any]:
    """Regenerate draft via LLM and update DB."""
    message_id = body.get("message_id")
    if not message_id:
        raise HTTPException(status_code=400, detail="message_id required")
    feedback = body.get("feedback", "")

    row = await db.get_draft_by_message_id(message_id)
    if not row:
        raise HTTPException(status_code=404, detail="Draft not found")

    result = await regenerate_draft(
        thread_text=row.get("thread_context") or row.get("full_email", ""),
        previous_draft=row.get("draft", ""),
        feedback=feedback,
    )
    await db.update_draft(message_id, result.draft_reply, result.summary)
    logger.info("Regenerated draft for %s", message_id)
    return {
        "message_id": message_id,
        "draft": result.draft_reply,
        "summary": result.summary,
    }
