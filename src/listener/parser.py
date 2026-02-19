from __future__ import annotations

import email
import logging
import re
from dataclasses import dataclass, field
from email.header import decode_header
from email.message import Message
from email.utils import parseaddr
from typing import Optional

import html2text

logger = logging.getLogger(__name__)

# Prevent memory DoS from oversized emails (10MB max body)
_MAX_BODY_BYTES = 10 * 1024 * 1024

_h2t = html2text.HTML2Text()
_h2t.ignore_links = False
_h2t.ignore_images = True
_h2t.body_width = 0


@dataclass(slots=True)
class ParsedEmail:
    message_id: str
    subject: str
    sender: str
    sender_name: str
    to: str
    date: str
    in_reply_to: str
    references: list[str] = field(default_factory=list)
    body: str = ""
    thread_id: str = ""
    account: str = ""
    thread_context: str = ""


def _decode_header_value(raw: Optional[str]) -> str:
    if not raw:
        return ""
    parts: list[str] = []
    for fragment, charset in decode_header(raw):
        if isinstance(fragment, bytes):
            parts.append(fragment.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(fragment)
    return " ".join(parts)


def _extract_body(msg: Message) -> str:
    """Walk MIME parts: prefer text/plain, fall back to text/html."""
    plain_parts: list[str] = []
    html_parts: list[str] = []
    total_bytes = 0

    def _append_text(ct: str, text: str) -> None:
        nonlocal total_bytes
        if total_bytes >= _MAX_BODY_BYTES:
            return
        remaining = _MAX_BODY_BYTES - total_bytes
        encoded = text.encode("utf-8", errors="replace")
        chunk = encoded[:remaining].decode("utf-8", errors="replace")
        total_bytes += len(encoded[:remaining])
        if ct == "text/plain":
            plain_parts.append(chunk)
        elif ct == "text/html":
            html_parts.append(chunk)

    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            disp = str(part.get("Content-Disposition", ""))
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            if total_bytes >= _MAX_BODY_BYTES:
                break
            charset = part.get_content_charset() or "utf-8"
            text = payload.decode(charset, errors="replace")
            if ct == "text/plain":
                _append_text("text/plain", text)
            elif ct == "text/html":
                _append_text("text/html", text)
    else:
        payload = msg.get_payload(decode=True)
        if payload and total_bytes < _MAX_BODY_BYTES:
            charset = msg.get_content_charset() or "utf-8"
            text = payload.decode(charset, errors="replace")
            ct = "text/html" if msg.get_content_type() == "text/html" else "text/plain"
            _append_text(ct, text)

    if plain_parts:
        return "\n".join(plain_parts).strip()
    if html_parts:
        return _h2t.handle("\n".join(html_parts)).strip()
    return ""


def _parse_references(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    return re.findall(r"<[^>]+>", raw)


def parse_raw_email(raw_bytes: bytes) -> ParsedEmail:
    msg = email.message_from_bytes(raw_bytes)

    message_id = _decode_header_value(msg.get("Message-ID", ""))
    subject = _decode_header_value(msg.get("Subject", ""))
    from_header = _decode_header_value(msg.get("From", ""))
    sender_name, sender_addr = parseaddr(from_header)
    to = _decode_header_value(msg.get("To", ""))
    date = _decode_header_value(msg.get("Date", ""))
    in_reply_to = _decode_header_value(msg.get("In-Reply-To", ""))
    references = _parse_references(msg.get("References"))

    body = _extract_body(msg)

    thread_id = references[0] if references else (in_reply_to or message_id)

    return ParsedEmail(
        message_id=message_id,
        subject=subject,
        sender=sender_addr,
        sender_name=sender_name or sender_addr,
        to=to,
        date=date,
        in_reply_to=in_reply_to,
        references=references,
        body=body,
        thread_id=thread_id,
    )
