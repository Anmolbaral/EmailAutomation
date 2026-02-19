"""Smoke tests: real connectivity probes for every external service.

These open a real socket / HTTP connection, verify the handshake succeeds,
then immediately disconnect. They would have caught the SSL cert bug.

Run:  pytest -m smoke
"""
from __future__ import annotations

import asyncio
import os
import ssl

import certifi
import pytest

from tests.conftest import (
    skip_no_gmail,
    skip_no_openai,
    skip_no_supabase,
)


# ── IMAP (Gmail) ─────────────────────────────────────────────────────────

@pytest.mark.smoke
@skip_no_gmail
@pytest.mark.asyncio
async def test_imap_ssl_handshake() -> None:
    """TLS handshake to imap.gmail.com:993 completes without SSL errors."""
    from aioimaplib import IMAP4_SSL

    from src.listener.imap_client import _make_ssl_context

    client = IMAP4_SSL(
        host="imap.gmail.com", port=993, ssl_context=_make_ssl_context()
    )
    try:
        await asyncio.wait_for(client.wait_hello_from_server(), timeout=15)
    finally:
        try:
            await client.logout()
        except Exception:
            pass


@pytest.mark.smoke
@skip_no_gmail
@pytest.mark.asyncio
async def test_imap_login_and_select_inbox() -> None:
    """Full IMAP login + SELECT INBOX succeeds with real credentials."""
    from aioimaplib import IMAP4_SSL

    from src.listener.imap_client import _make_ssl_context

    addr = os.environ["GMAIL_ADDRESS1"]
    pwd = os.environ["GMAIL_APP_PASSWORD1"]

    client = IMAP4_SSL(
        host="imap.gmail.com", port=993, ssl_context=_make_ssl_context()
    )
    try:
        await asyncio.wait_for(client.wait_hello_from_server(), timeout=15)
        resp = await client.login(addr, pwd)
        assert resp.result == "OK", f"Login failed: {resp}"
        resp = await client.select("INBOX")
        assert resp.result == "OK", f"SELECT INBOX failed: {resp}"
    finally:
        try:
            await client.logout()
        except Exception:
            pass


# ── SMTP (Gmail) ─────────────────────────────────────────────────────────

@pytest.mark.smoke
@skip_no_gmail
def test_smtp_ssl_handshake() -> None:
    """TLS handshake to smtp.gmail.com:465 completes without SSL errors."""
    import smtplib

    ctx = ssl.create_default_context(cafile=certifi.where())
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=15) as server:
        server.noop()


@pytest.mark.smoke
@skip_no_gmail
def test_smtp_login() -> None:
    """SMTP login succeeds with real credentials."""
    import smtplib

    addr = os.environ["GMAIL_ADDRESS1"]
    pwd = os.environ["GMAIL_APP_PASSWORD1"]

    ctx = ssl.create_default_context(cafile=certifi.where())
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=15) as server:
        server.login(addr, pwd)


# ── Supabase ─────────────────────────────────────────────────────────────

@pytest.mark.smoke
@skip_no_supabase
def test_supabase_reachable() -> None:
    """Supabase REST API responds to a simple SELECT."""
    from supabase import create_client

    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_ANON_KEY"]
    client = create_client(url, key)
    resp = client.table("processed_emails").select("id").limit(1).execute()
    assert isinstance(resp.data, list)


@pytest.mark.smoke
@skip_no_supabase
def test_supabase_agent_config_reachable() -> None:
    """Supabase agent_config table is accessible."""
    from supabase import create_client

    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_ANON_KEY"]
    client = create_client(url, key)
    resp = client.table("agent_config").select("key").limit(1).execute()
    assert isinstance(resp.data, list)


# ── OpenAI ───────────────────────────────────────────────────────────────

@pytest.mark.smoke
@skip_no_openai
@pytest.mark.asyncio
async def test_openai_api_reachable() -> None:
    """OpenAI API responds to a minimal completion request."""
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
    resp = await client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "Reply with the word 'ok'."}],
        max_tokens=5,
    )
    assert resp.choices[0].message.content is not None
    assert len(resp.choices[0].message.content) > 0
