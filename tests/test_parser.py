"""Unit tests for email parser."""
from __future__ import annotations

import pytest

from src.listener.parser import ParsedEmail, parse_raw_email


def test_parse_raw_email_plain(sample_raw_email: bytes) -> None:
    """Parse plain text email extracts all fields correctly."""
    parsed = parse_raw_email(sample_raw_email)
    assert parsed.message_id == "<test-msg-123@example.com>"
    assert parsed.subject == "Test Subject"
    assert parsed.sender == "sender@example.com"
    assert parsed.sender_name == "Test Sender"
    assert parsed.to == "recipient@example.com"
    assert "Hello, this is the email body" in parsed.body


def test_parse_raw_email_html(sample_raw_email_html: bytes) -> None:
    """Parse HTML email converts to plain text."""
    parsed = parse_raw_email(sample_raw_email_html)
    assert parsed.message_id == "<html-msg-456@example.com>"
    assert parsed.subject == "HTML Email"
    assert "Hello" in parsed.body
    assert "world" in parsed.body


def test_parse_raw_email_missing_message_id() -> None:
    """Email without Message-ID gets empty string (caller should skip)."""
    raw = b"""From: a@b.com
To: b@a.com
Subject: No ID
Date: Mon, 18 Feb 2025 10:00:00 +0000

Body
"""
    parsed = parse_raw_email(raw)
    assert parsed.message_id == ""


def test_parse_raw_email_references() -> None:
    """References header is parsed into list."""
    raw = b"""From: a@b.com
To: b@a.com
Subject: Thread
Message-ID: <msg3@example.com>
In-Reply-To: <msg2@example.com>
References: <msg1@example.com> <msg2@example.com>
Date: Mon, 18 Feb 2025 10:00:00 +0000

Body
"""
    parsed = parse_raw_email(raw)
    assert parsed.references == ["<msg1@example.com>", "<msg2@example.com>"]
    assert parsed.thread_id == "<msg1@example.com>"


def test_parse_raw_email_multipart() -> None:
    """Multipart email prefers text/plain over HTML."""
    raw = b"""MIME-Version: 1.0
Content-Type: multipart/alternative; boundary="bound"

--bound
Content-Type: text/plain; charset=utf-8

Plain text body here.

--bound
Content-Type: text/html; charset=utf-8

<html><body>HTML body</body></html>
--bound--
"""
    # Add minimal headers for parsing
    full = b"From: a@b.com\nTo: b@a.com\nSubject: X\nMessage-ID: <m@x>\nDate: Mon, 18 Feb 2025 10:00:00 +0000\n" + raw
    parsed = parse_raw_email(full)
    assert "Plain text body here" in parsed.body


def test_parse_raw_email_empty_body() -> None:
    """Email with no body returns empty body."""
    raw = b"""From: a@b.com
To: b@a.com
Subject: Empty
Message-ID: <empty@x.com>
Date: Mon, 18 Feb 2025 10:00:00 +0000

"""
    parsed = parse_raw_email(raw)
    assert parsed.body == ""
    assert parsed.message_id == "<empty@x.com>"


def test_parse_raw_email_sender_name_fallback() -> None:
    """When From has no display name, sender_name falls back to address."""
    raw = b"""From: plain@example.com
To: b@a.com
Subject: X
Message-ID: <plain@x.com>
Date: Mon, 18 Feb 2025 10:00:00 +0000

Body
"""
    parsed = parse_raw_email(raw)
    assert parsed.sender == "plain@example.com"
    assert parsed.sender_name == "plain@example.com"


def test_parse_raw_email_utf8_subject() -> None:
    """Subject with UTF-8 is decoded correctly."""
    raw = b"""From: a@b.com
To: b@a.com
Subject: =?UTF-8?B?SGVsbG8gV29ybGQ=?=
Message-ID: <utf8@x.com>
Date: Mon, 18 Feb 2025 10:00:00 +0000

Body
"""
    parsed = parse_raw_email(raw)
    assert "Hello" in parsed.subject and "World" in parsed.subject


def test_parse_raw_email_attachment_skipped() -> None:
    """Attachment parts are skipped, only text body is extracted."""
    raw = b"""MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="b"

--b
Content-Type: text/plain; charset=utf-8

Main body text.

--b
Content-Disposition: attachment; filename="file.txt"
Content-Type: text/plain

Attachment content here.
--b--
"""
    full = b"From: a@b.com\nTo: b@a.com\nSubject: X\nMessage-ID: <att@x>\nDate: Mon, 18 Feb 2025 10:00:00 +0000\n" + raw
    parsed = parse_raw_email(full)
    assert "Main body text" in parsed.body
    assert "Attachment content" not in parsed.body
