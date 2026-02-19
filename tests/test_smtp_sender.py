"""SMTP sender tests: real connectivity + unit tests for header sanitization.

The smoke test verifies we can actually connect to smtp.gmail.com.
Unit tests verify header injection prevention and message construction.
"""
from __future__ import annotations

import os
import ssl
from unittest.mock import MagicMock, patch

import certifi
import pytest

from src.executor.smtp_sender import _sanitize_header, send_reply
from tests.conftest import skip_no_gmail


# ── Real SMTP connectivity tests ────────────────────────────────────────

@pytest.mark.integration
@skip_no_gmail
def test_smtp_real_login() -> None:
    """SMTP_SSL login succeeds with real credentials."""
    import smtplib

    addr = os.environ["GMAIL_ADDRESS1"]
    pwd = os.environ["GMAIL_APP_PASSWORD1"]
    ctx = ssl.create_default_context(cafile=certifi.where())

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=15) as server:
        server.login(addr, pwd)
        status, _ = server.noop()
        assert status == 250


# ── Unit tests: _sanitize_header ─────────────────────────────────────────

def test_sanitize_header_normal() -> None:
    assert _sanitize_header("Hello World") == "Hello World"


def test_sanitize_header_empty() -> None:
    assert _sanitize_header("") == ""


def test_sanitize_header_crlf_injection() -> None:
    assert _sanitize_header("Subject\r\nX-Injected: evil") == "Subject X-Injected: evil"


def test_sanitize_header_newline_injection() -> None:
    assert _sanitize_header("Hi\nMalicious: header") == "Hi Malicious: header"


def test_sanitize_header_multiple_newlines() -> None:
    assert _sanitize_header("A\r\n\r\nB\nC") == "A B C"


def test_sanitize_header_strips_whitespace() -> None:
    assert _sanitize_header("  subject  ") == "subject"


# ── Unit tests: send_reply message construction ─────────────────────────

@pytest.mark.asyncio
async def test_send_reply_constructs_correct_message() -> None:
    """send_reply builds a MIMEText with correct headers."""
    mock_smtp = MagicMock()
    with patch("src.executor.smtp_sender.smtplib.SMTP_SSL", mock_smtp):
        await send_reply(
            from_address="me@gmail.com",
            from_password="app-pass",
            to="them@example.com",
            subject="Re: Hi",
            body="Reply body",
            in_reply_to="<msg@x.com>",
            references="<msg@x.com>",
        )

    mock_smtp.return_value.__enter__.return_value.login.assert_called_once_with(
        "me@gmail.com", "app-pass"
    )
    send_message = mock_smtp.return_value.__enter__.return_value.send_message
    send_message.assert_called_once()
    msg = send_message.call_args[0][0]
    assert msg["From"] == "me@gmail.com"
    assert msg["To"] == "them@example.com"
    assert msg["Subject"] == "Re: Hi"
    assert msg["In-Reply-To"] == "<msg@x.com>"
    assert msg["References"] == "<msg@x.com>"
    payload = msg.get_payload(decode=True)
    assert payload is not None
    assert payload.decode("utf-8") == "Reply body"


@pytest.mark.asyncio
async def test_send_reply_adds_re_prefix() -> None:
    """Subject without Re: gets Re: prefix."""
    mock_smtp = MagicMock()
    with patch("src.executor.smtp_sender.smtplib.SMTP_SSL", mock_smtp):
        await send_reply(
            from_address="a@b.com",
            from_password="p",
            to="b@a.com",
            subject="Original Subject",
            body="Body",
            in_reply_to="",
            references="",
        )
    msg = mock_smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert msg["Subject"] == "Re: Original Subject"


@pytest.mark.asyncio
async def test_send_reply_preserves_existing_re_prefix() -> None:
    """Subject already starting with Re: is not doubled."""
    mock_smtp = MagicMock()
    with patch("src.executor.smtp_sender.smtplib.SMTP_SSL", mock_smtp):
        await send_reply(
            from_address="a@b.com",
            from_password="p",
            to="b@a.com",
            subject="Re: Already has prefix",
            body="Body",
            in_reply_to="",
            references="",
        )
    msg = mock_smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert msg["Subject"] == "Re: Already has prefix"
    assert not msg["Subject"].startswith("Re: Re:")


@pytest.mark.asyncio
async def test_send_reply_sanitizes_injected_headers() -> None:
    """Injection attempts in To/subject are neutralized."""
    mock_smtp = MagicMock()
    with patch("src.executor.smtp_sender.smtplib.SMTP_SSL", mock_smtp):
        await send_reply(
            from_address="a@b.com",
            from_password="p",
            to="victim@x.com\r\nBcc: attacker@evil.com",
            subject="Hi\r\nX-Inject: bad",
            body="Body",
            in_reply_to="",
            references="",
        )
    msg = mock_smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert "\r\n" not in msg["To"]
    assert "\r\n" not in msg["Subject"]


@pytest.mark.asyncio
async def test_send_reply_references_fallback_to_in_reply_to() -> None:
    """When references is empty, References header falls back to in_reply_to."""
    mock_smtp = MagicMock()
    with patch("src.executor.smtp_sender.smtplib.SMTP_SSL", mock_smtp):
        await send_reply(
            from_address="a@b.com",
            from_password="p",
            to="b@a.com",
            subject="Re: Test",
            body="Body",
            in_reply_to="<orig@msg.com>",
            references="",
        )
    msg = mock_smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert msg["References"] == "<orig@msg.com>"
