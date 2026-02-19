from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

from uvicorn import Config, Server

from src.api import app as fastapi_app
from src.config import config, GmailAccount  # noqa: F401 — validates env on import
from src.db import client as db
from src.listener.imap_client import ImapListener
from src.llm.engine import generate_summary

logger = logging.getLogger("email_agent")

_shutdown = asyncio.Event()


# ── Inbound pipeline ────────────────────────────────────────────────

async def inbound_pipeline(acct: GmailAccount) -> None:
    """IMAP IDLE → parse → deduplicate → LLM summary → Supabase.

    Drafts are NOT generated automatically; the user picks a tone in the
    PWA and the draft is created on-demand via the API.
    """
    listener = ImapListener(acct.address, acct.app_password)

    async for email_msg in listener.listen():
        if _shutdown.is_set():
            break

        try:
            mid = email_msg.message_id
            if not mid:
                logger.warning("Skipping email with empty Message-ID")
                continue

            if await db.is_duplicate(mid):
                logger.debug("Duplicate, skipping %s", mid)
                continue

            thread_ctx = email_msg.thread_context or email_msg.body

            await db.insert_email(
                message_id=mid,
                sender=email_msg.sender,
                subject=email_msg.subject,
                thread_id=email_msg.thread_id,
                status="processing",
                account=acct.address,
                sender_name=email_msg.sender_name or "",
                thread_context=thread_ctx,
            )

            logger.info("Summarising email from %s — %s (%s)",
                        email_msg.sender, email_msg.subject, acct.address)

            summary = await generate_summary(
                thread_text=thread_ctx,
                sender=email_msg.sender,
                subject=email_msg.subject,
            )

            await db.update_to_summarized(
                message_id=mid,
                summary=summary,
                full_email=email_msg.body,
                urgency="Low",
                sender_name=email_msg.sender_name or "",
            )
            logger.info("Summary ready for %s (draft on-demand)", mid)

        except Exception:
            logger.exception("Failed to process email %s",
                             getattr(email_msg, "message_id", "unknown"))


# ── API server ───────────────────────────────────────────────────────

async def serve_api() -> None:
    """Run FastAPI with uvicorn as asyncio task."""
    port = int(os.environ.get("PORT", "8000"))
    server_config = Config(
        fastapi_app,
        host="0.0.0.0",
        port=port,
    )
    server = Server(server_config)
    await server.serve()


# ── Entry point ──────────────────────────────────────────────────────

def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )


def _handle_signals() -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda: _shutdown.set())


async def _run() -> None:
    _handle_signals()
    logger.info("Email Agent starting …")

    tasks: list[asyncio.Task[None]] = [
        asyncio.create_task(serve_api(), name="api"),
    ]
    for acct in config.gmail_accounts:
        tasks.append(
            asyncio.create_task(inbound_pipeline(acct), name=f"inbound-{acct.address}")
        )

    done, _ = await asyncio.wait(
        tasks,
        return_when=asyncio.FIRST_COMPLETED,
    )

    for task in done:
        if task.exception():
            logger.error("Task %s crashed: %s", task.get_name(),
                         task.exception())

    _shutdown.set()
    logger.info("Shutting down …")


def main() -> None:
    _setup_logging()
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        logger.info("Interrupted — goodbye")


if __name__ == "__main__":
    main()
