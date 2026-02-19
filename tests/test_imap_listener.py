"""IMAP listener tests: real connection + unit-level logic tests.

The smoke/integration tests hit the real Gmail IMAP server.
Unit tests verify listen() flow control with mocks (but _connect is
separately tested with a real server in test_smoke.py).
"""
from __future__ import annotations

import asyncio
import os
from unittest.mock import AsyncMock, patch

import pytest

from src.listener.imap_client import ImapListener, _make_ssl_context
from src.listener.parser import ParsedEmail
from tests.conftest import skip_no_gmail


# ── Real IMAP integration tests ─────────────────────────────────────────

@pytest.mark.integration
@skip_no_gmail
@pytest.mark.asyncio
async def test_real_connect_and_disconnect() -> None:
    """ImapListener._connect succeeds with real creds, then disconnects."""
    addr = os.environ["GMAIL_ADDRESS1"]
    pwd = os.environ["GMAIL_APP_PASSWORD1"]
    listener = ImapListener(addr, pwd)

    await listener._connect()
    assert listener._client is not None

    await listener._disconnect()
    assert listener._client is None


@pytest.mark.integration
@skip_no_gmail
@pytest.mark.asyncio
async def test_real_fetch_latest_returns_list() -> None:
    """_fetch_latest returns a list (possibly empty) of ParsedEmail."""
    addr = os.environ["GMAIL_ADDRESS1"]
    pwd = os.environ["GMAIL_APP_PASSWORD1"]
    listener = ImapListener(addr, pwd)

    try:
        await listener._connect()
        emails = await listener._fetch_latest()
        assert isinstance(emails, list)
        for e in emails:
            assert isinstance(e, ParsedEmail)
            assert e.account == addr
    finally:
        await listener._disconnect()


@pytest.mark.integration
@skip_no_gmail
@pytest.mark.asyncio
async def test_real_search_unseen_does_not_crash() -> None:
    """SEARCH UNSEEN command completes without error."""
    addr = os.environ["GMAIL_ADDRESS1"]
    pwd = os.environ["GMAIL_APP_PASSWORD1"]
    listener = ImapListener(addr, pwd)

    try:
        await listener._connect()
        assert listener._client is not None
        resp = await listener._client.search("UNSEEN")
        assert resp.result == "OK"
    finally:
        await listener._disconnect()


@pytest.mark.integration
@skip_no_gmail
@pytest.mark.asyncio
async def test_ssl_context_uses_certifi() -> None:
    """_make_ssl_context creates a context that can handshake with Gmail."""
    from aioimaplib import IMAP4_SSL

    ctx = _make_ssl_context()
    client = IMAP4_SSL(host="imap.gmail.com", port=993, ssl_context=ctx)
    try:
        await asyncio.wait_for(client.wait_hello_from_server(), timeout=15)
    finally:
        try:
            await client.logout()
        except Exception:
            pass


@pytest.mark.integration
@skip_no_gmail
@pytest.mark.asyncio
async def test_bad_password_raises_connection_error() -> None:
    """Login with wrong password raises ConnectionError, not a hang."""
    addr = os.environ["GMAIL_ADDRESS1"]
    listener = ImapListener(addr, "wrong-password-12345")

    with pytest.raises(ConnectionError, match="login failed"):
        await listener._connect()

    await listener._disconnect()


# ── Unit tests (logic, mocked network) ──────────────────────────────────

@pytest.mark.asyncio
async def test_listen_yields_initial_unread_before_idle() -> None:
    """listen() must fetch existing unread emails on connect, before IDLE."""
    sample = ParsedEmail(
        message_id="<test@example.com>",
        subject="Test",
        sender="a@b.com",
        sender_name="A",
        to="b@a.com",
        date="",
        in_reply_to="",
        references=[],
        body="Hi",
        thread_id="",
        account="",
    )

    with (
        patch.object(ImapListener, "_connect", new_callable=AsyncMock),
        patch.object(
            ImapListener, "_fetch_latest", new_callable=AsyncMock
        ) as mock_fetch,
        patch.object(ImapListener, "_idle_wait", new_callable=AsyncMock) as mock_idle,
        patch(
            "src.listener.imap_client.asyncio.sleep", new_callable=AsyncMock
        ) as mock_sleep,
    ):
        mock_fetch.return_value = [sample]
        mock_idle.side_effect = Exception("stop")
        mock_sleep.side_effect = Exception("stop")

        listener = ImapListener("test@example.com", "password")
        emails: list[ParsedEmail] = []
        try:
            async for email_msg in listener.listen():
                emails.append(email_msg)
                break
        except Exception:
            pass

        assert mock_fetch.await_count >= 1
        assert len(emails) == 1
        assert emails[0].message_id == "<test@example.com>"


@pytest.mark.asyncio
async def test_listen_retries_on_connection_error() -> None:
    """listen() catches ConnectionError and retries with exponential backoff."""
    from src.listener.imap_client import _BACKOFF_BASE

    call_count = 0
    sleep_values: list[float] = []

    async def failing_connect(self: ImapListener) -> None:
        nonlocal call_count
        call_count += 1
        raise ConnectionError("simulated failure")

    async def capture_sleep(seconds: float) -> None:
        sleep_values.append(seconds)
        if len(sleep_values) >= 3:
            raise KeyboardInterrupt("stop test")

    with (
        patch.object(ImapListener, "_connect", failing_connect),
        patch.object(ImapListener, "_disconnect", new_callable=AsyncMock),
        patch("src.listener.imap_client.asyncio.sleep", side_effect=capture_sleep),
    ):
        listener = ImapListener("test@example.com", "password")
        try:
            async for _ in listener.listen():
                pass
        except (KeyboardInterrupt, Exception):
            pass

        assert call_count >= 3
        assert listener._backoff > _BACKOFF_BASE
        assert sleep_values[1] > sleep_values[0], "Backoff should increase"


@pytest.mark.asyncio
async def test_listen_backoff_caps_at_max() -> None:
    """Backoff should cap at _BACKOFF_CAP, never grow unbounded."""
    from src.listener.imap_client import _BACKOFF_CAP

    sleep_count = 0

    async def always_fail(self: ImapListener) -> None:
        raise ConnectionError("fail")

    async def counting_sleep(seconds: float) -> None:
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 15:
            raise KeyboardInterrupt("stop")

    with (
        patch.object(ImapListener, "_connect", always_fail),
        patch.object(ImapListener, "_disconnect", new_callable=AsyncMock),
        patch("src.listener.imap_client.asyncio.sleep", side_effect=counting_sleep),
    ):
        listener = ImapListener("test@example.com", "password")
        try:
            async for _ in listener.listen():
                pass
        except (KeyboardInterrupt, Exception):
            pass

        assert listener._backoff <= _BACKOFF_CAP
