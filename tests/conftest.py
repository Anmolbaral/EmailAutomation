"""Pytest fixtures and configuration for multi-layer test suite.

Layers:
    unit        – Pure logic, no network, always runs.
    smoke       – Quick real-connection checks (connect → disconnect).
    integration – Full round-trips against live services.

Run examples:
    pytest                          # unit only (default)
    pytest -m smoke                 # connectivity probes
    pytest -m integration           # real service round-trips
    pytest -m "smoke or integration" # everything that hits the network
"""
from __future__ import annotations

import asyncio
import os
import uuid
from typing import AsyncGenerator, Generator

import pytest
from dotenv import load_dotenv

from src.listener.parser import ParsedEmail

# ── Load .env so credentials are available in tests ──────────────────────

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


# ── Credential helpers ───────────────────────────────────────────────────

def _env(key: str) -> str:
    return os.environ.get(key, "").strip()


def has_gmail_creds() -> bool:
    return bool(_env("GMAIL_ADDRESS1") and _env("GMAIL_APP_PASSWORD1"))


def has_supabase_creds() -> bool:
    return bool(_env("SUPABASE_URL") and _env("SUPABASE_ANON_KEY"))


def has_openai_creds() -> bool:
    return bool(_env("OPENAI_API_KEY"))


skip_no_gmail = pytest.mark.skipif(
    not has_gmail_creds(), reason="GMAIL_ADDRESS1 / GMAIL_APP_PASSWORD1 not set"
)
skip_no_supabase = pytest.mark.skipif(
    not has_supabase_creds(), reason="SUPABASE_URL / SUPABASE_ANON_KEY not set"
)
skip_no_openai = pytest.mark.skipif(
    not has_openai_creds(), reason="OPENAI_API_KEY not set"
)


# ── Reusable fixtures ───────────────────────────────────────────────────

@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def sample_raw_email() -> bytes:
    """Minimal valid RFC822 email for parser tests."""
    return b"""From: "Test Sender" <sender@example.com>
To: recipient@example.com
Subject: Test Subject
Message-ID: <test-msg-123@example.com>
Date: Mon, 18 Feb 2025 10:00:00 +0000
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Hello, this is the email body.
"""


@pytest.fixture
def sample_raw_email_html() -> bytes:
    """Email with HTML body for parser tests."""
    return b"""From: sender@example.com
To: recipient@example.com
Subject: HTML Email
Message-ID: <html-msg-456@example.com>
Date: Mon, 18 Feb 2025 10:00:00 +0000
MIME-Version: 1.0
Content-Type: text/html; charset=utf-8

<html><body><p>Hello <b>world</b>.</p></body></html>
"""


@pytest.fixture
def sample_parsed_email() -> ParsedEmail:
    """Pre-built ParsedEmail for pipeline tests."""
    return ParsedEmail(
        message_id="<test-msg-789@example.com>",
        subject="Meeting Request",
        sender="sender@example.com",
        sender_name="Test Sender",
        to="me@example.com",
        date="Mon, 18 Feb 2025 10:00:00 +0000",
        in_reply_to="",
        references=[],
        body="Hi, can we schedule a meeting for next week?",
        thread_id="<test-msg-789@example.com>",
    )


def unique_message_id() -> str:
    """Generate a unique message-id safe for test isolation."""
    return f"<test-{uuid.uuid4().hex[:12]}@pytest.local>"


# ── Real Supabase client fixture ─────────────────────────────────────────

@pytest.fixture
async def supabase_client():
    """Yield a real Supabase client. Skips if creds missing."""
    pytest.importorskip("supabase")
    if not has_supabase_creds():
        pytest.skip("Supabase credentials not set")

    from supabase import create_client
    client = create_client(_env("SUPABASE_URL"), _env("SUPABASE_ANON_KEY"))
    yield client


@pytest.fixture
async def supabase_cleanup(supabase_client) -> AsyncGenerator[list[str], None]:
    """Track message_ids inserted during test; delete them on teardown."""
    ids: list[str] = []
    yield ids
    for mid in ids:
        try:
            supabase_client.table("processed_emails").delete().eq(
                "message_id", mid
            ).execute()
        except Exception:
            pass
