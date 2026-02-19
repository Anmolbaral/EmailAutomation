from __future__ import annotations

import asyncio
import logging
import re
import smtplib
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

# CRLF/newline in headers can inject extra SMTP headers (CVE-2020-28040-style)
_HEADER_INJECTION_PATTERN = re.compile(r"[\r\n]+")


def _sanitize_header(value: str) -> str:
    """Remove CRLF and newlines to prevent header injection."""
    if not value:
        return value
    return _HEADER_INJECTION_PATTERN.sub(" ", value).strip()


async def send_reply(
    from_address: str,
    from_password: str,
    to: str,
    subject: str,
    body: str,
    in_reply_to: str,
    references: str,
) -> None:
    def _send() -> None:
        msg = MIMEText(body, "plain", "utf-8")
        msg["From"] = from_address
        msg["To"] = _sanitize_header(to)
        subj = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        msg["Subject"] = _sanitize_header(subj)

        if in_reply_to:
            msg["In-Reply-To"] = _sanitize_header(in_reply_to)
        if references:
            msg["References"] = _sanitize_header(references)
        elif in_reply_to:
            msg["References"] = _sanitize_header(in_reply_to)

        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT) as server:
            server.login(from_address, from_password)
            server.send_message(msg)

        logger.info("Sent reply from %s to %s — subject: %s", from_address, to, msg["Subject"])

    await asyncio.to_thread(_send)
