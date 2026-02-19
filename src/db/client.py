from __future__ import annotations

import asyncio
import logging

from supabase import create_client, Client

from src.config import config

logger = logging.getLogger(__name__)

_client: Client | None = None


def _get_client() -> Client:
    global _client
    if _client is None:
        _client = create_client(config.supabase_url, config.supabase_anon_key)
    return _client


async def is_duplicate(message_id: str) -> bool:
    def _query() -> bool:
        resp = (
            _get_client()
            .table("processed_emails")
            .select("id")
            .eq("message_id", message_id)
            .execute()
        )
        return len(resp.data) > 0

    return await asyncio.to_thread(_query)


async def insert_email(
    message_id: str,
    sender: str,
    subject: str,
    thread_id: str = "",
    status: str = "processing",
    account: str = "",
    sender_name: str = "",
    thread_context: str = "",
) -> None:
    def _insert() -> None:
        payload: dict = {
            "message_id": message_id,
            "sender": sender,
            "subject": subject,
            "thread_id": thread_id,
            "status": status,
            "account": account,
        }
        if sender_name:
            payload["sender_name"] = sender_name
        if thread_context:
            payload["thread_context"] = thread_context
        _get_client().table("processed_emails").insert(payload).execute()

    await asyncio.to_thread(_insert)
    logger.info("Inserted email %s with status=%s", message_id, status)


async def update_to_summarized(
    message_id: str,
    summary: str,
    full_email: str,
    urgency: str = "Low",
    sender_name: str = "",
) -> None:
    """Set status to 'summarized' after auto-summary. Draft stays NULL."""
    def _update() -> None:
        payload: dict = {
            "status": "summarized",
            "summary": summary,
            "full_email": full_email,
            "urgency": urgency,
        }
        if sender_name:
            payload["sender_name"] = sender_name
        (
            _get_client()
            .table("processed_emails")
            .update(payload)
            .eq("message_id", message_id)
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Updated email %s to summarized", message_id)


async def update_to_drafted(
    message_id: str,
    draft: str,
    tone: str,
) -> None:
    """Set status to 'drafted' after on-demand draft generation."""
    def _update() -> None:
        (
            _get_client()
            .table("processed_emails")
            .update({"status": "drafted", "draft": draft, "tone": tone})
            .eq("message_id", message_id)
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Updated email %s to drafted (tone=%s)", message_id, tone)


async def get_actionable_emails() -> list[dict]:
    """Fetch emails with status 'summarized' or 'drafted' for PWA display."""
    def _query() -> list[dict]:
        resp = (
            _get_client()
            .table("processed_emails")
            .select("message_id, subject, sender, sender_name, account, summary, draft, full_email, urgency, tone, status, thread_context")
            .in_("status", ["summarized", "drafted"])
            .order("created_at", desc=True)
            .execute()
        )
        return resp.data or []

    return await asyncio.to_thread(_query)


async def get_pending_drafts() -> list[dict]:
    """Fetch all emails with status=drafted for PWA display."""
    def _query() -> list[dict]:
        resp = (
            _get_client()
            .table("processed_emails")
            .select("message_id, subject, sender, sender_name, account, summary, draft, full_email, urgency, thread_context")
            .eq("status", "drafted")
            .order("created_at", desc=True)
            .execute()
        )
        return resp.data or []

    return await asyncio.to_thread(_query)


async def update_draft(message_id: str, draft: str, summary: str) -> None:
    """Update draft and summary after regeneration."""
    def _update() -> None:
        (
            _get_client()
            .table("processed_emails")
            .update({"draft": draft, "summary": summary})
            .eq("message_id", message_id)
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Updated draft for %s", message_id)


async def get_email_by_message_id(message_id: str) -> dict | None:
    """Fetch email row by message_id (any actionable status)."""
    def _query() -> dict | None:
        resp = (
            _get_client()
            .table("processed_emails")
            .select("*")
            .eq("message_id", message_id)
            .in_("status", ["summarized", "drafted"])
            .limit(1)
            .execute()
        )
        return resp.data[0] if resp.data else None

    return await asyncio.to_thread(_query)


async def get_draft_by_message_id(message_id: str) -> dict | None:
    """Fetch full draft row by message_id for approve/regenerate."""
    def _query() -> dict | None:
        resp = (
            _get_client()
            .table("processed_emails")
            .select("*")
            .eq("message_id", message_id)
            .eq("status", "drafted")
            .limit(1)
            .execute()
        )
        return resp.data[0] if resp.data else None

    return await asyncio.to_thread(_query)


async def update_status(message_id: str, status: str) -> None:
    def _update() -> None:
        (
            _get_client()
            .table("processed_emails")
            .update({"status": status})
            .eq("message_id", message_id)
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Updated email %s -> status=%s", message_id, status)


async def mark_as_seen(message_id: str) -> None:
    """Dismiss an email from the inbox by setting status to 'seen'."""
    def _update() -> None:
        (
            _get_client()
            .table("processed_emails")
            .update({"status": "seen"})
            .eq("message_id", message_id)
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Marked email %s as seen", message_id)


async def get_seen_emails() -> list[dict]:
    """Fetch all emails with status='seen', newest first."""
    def _query() -> list[dict]:
        resp = (
            _get_client()
            .table("processed_emails")
            .select("message_id, subject, sender, sender_name, account, summary, urgency, status, updated_at")
            .eq("status", "seen")
            .order("updated_at", desc=True)
            .execute()
        )
        return resp.data or []

    return await asyncio.to_thread(_query)


async def unsee_email(message_id: str) -> None:
    """Move a seen email back to summarized (undo dismiss)."""
    def _update() -> None:
        (
            _get_client()
            .table("processed_emails")
            .update({"status": "summarized"})
            .eq("message_id", message_id)
            .eq("status", "seen")
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Moved email %s back to inbox (unsee)", message_id)


async def clear_draft(message_id: str) -> None:
    """Clear draft and tone, revert to summarized status."""
    def _update() -> None:
        (
            _get_client()
            .table("processed_emails")
            .update({"status": "summarized", "draft": "", "tone": ""})
            .eq("message_id", message_id)
            .execute()
        )

    await asyncio.to_thread(_update)
    logger.info("Cleared draft for %s, reverted to summarized", message_id)


async def get_config(key: str) -> str | None:
    def _query() -> str | None:
        resp = (
            _get_client()
            .table("agent_config")
            .select("value")
            .eq("key", key)
            .limit(1)
            .execute()
        )
        return resp.data[0]["value"] if resp.data else None

    return await asyncio.to_thread(_query)


async def set_config(key: str, value: str) -> None:
    def _upsert() -> None:
        _get_client().table("agent_config").upsert(
            {"key": key, "value": value}
        ).execute()

    await asyncio.to_thread(_upsert)
    logger.info("Set config %s", key)


async def delete_config(key: str) -> None:
    def _delete() -> None:
        _get_client().table("agent_config").delete().eq("key", key).execute()

    await asyncio.to_thread(_delete)
    logger.info("Deleted config %s", key)
