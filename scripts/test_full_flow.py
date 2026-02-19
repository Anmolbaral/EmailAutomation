#!/usr/bin/env python3
"""
End-to-end flow test: runs the full pipeline with a synthetic email.

Strategy:
1. Bypass IMAP — inject a synthetic ParsedEmail
2. Use real Supabase, OpenAI (requires .env)
3. Flow: insert → LLM draft → update_to_drafted

Run: python -m scripts.test_full_flow

Set DRY_RUN=1 to skip external calls and only validate structure.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("flow_test")


async def run_full_flow_test() -> None:
    """Execute full inbound pipeline with synthetic email."""
    from src.listener.parser import ParsedEmail

    body_text = "Hi! This is an automated flow test. Can we schedule a quick call next week?"
    thread_transcript = (
        "--- Message 1 (Date: Mon, 17 Feb 2025 09:00:00 +0000) ---\n"
        "From: me <me@example.com>\n"
        "Hey, are you free next week for a quick sync?\n\n"
        "--- Message 2 (Date: Mon, 18 Feb 2025 10:00:00 +0000) ---\n"
        "From: Test Sender <test-sender@example.com>\n"
        f"{body_text}"
    )

    synthetic = ParsedEmail(
        message_id=f"<flow-test-{int(time.time())}@test.local>",
        subject="Flow Test: Meeting Request",
        sender="test-sender@example.com",
        sender_name="Test Sender",
        to="me@example.com",
        date="Mon, 18 Feb 2025 10:00:00 +0000",
        in_reply_to="",
        references=[],
        body=body_text,
        thread_id="",
        thread_context=thread_transcript,
    )

    dry_run = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")

    from src.config import config
    from src.db import client as db
    from src.llm.engine import generate_summary

    accounts = config.gmail_accounts
    logger.info("Found %d Gmail account(s): %s",
                len(accounts), ", ".join(a.address for a in accounts))

    if dry_run:
        logger.info("DRY_RUN=1 — validating structure only (no external calls)")
        for acct in accounts:
            logger.info("  Would test: %s", acct.address)
        return

    passed = 0
    failed = 0

    for acct in accounts:
        tag = acct.address.split("@")[0]
        mid = f"<flow-test-{tag}-{int(time.time())}@test.local>"
        thread_ctx = synthetic.thread_context or synthetic.body

        logger.info("━━━ Testing account: %s ━━━", acct.address)

        try:
            logger.info("  1. Duplicate check for %s", mid)
            if await db.is_duplicate(mid):
                logger.warning("  Duplicate — skipping")
                continue

            logger.info("  2. Inserting email (account=%s)", acct.address)
            await db.insert_email(
                message_id=mid,
                sender=synthetic.sender,
                subject=synthetic.subject,
                thread_id=synthetic.thread_id,
                status="processing",
                account=acct.address,
                sender_name=synthetic.sender_name or "",
                thread_context=thread_ctx,
            )

            logger.info("  3. Generating summary via OpenAI")
            summary = await generate_summary(
                thread_text=thread_ctx,
                sender=synthetic.sender,
                subject=synthetic.subject,
            )
            logger.info("     Summary: %s", summary[:100])

            logger.info("  4. Updating to summarized")
            await db.update_to_summarized(
                message_id=mid,
                summary=summary,
                full_email=synthetic.body,
                urgency="Low",
                sender_name=synthetic.sender_name or "",
            )

            logger.info("  PASS: %s", acct.address)
            passed += 1

        except Exception:
            logger.exception("  FAIL: %s", acct.address)
            failed += 1

        await asyncio.sleep(0.5)

    logger.info("━━━ Results: %d passed, %d failed out of %d accounts ━━━",
                passed, failed, len(accounts))


def main() -> None:
    asyncio.run(run_full_flow_test())


if __name__ == "__main__":
    main()
