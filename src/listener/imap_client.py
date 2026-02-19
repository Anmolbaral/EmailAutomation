from __future__ import annotations

import asyncio
import logging
import re
import ssl
from typing import AsyncGenerator

import certifi
from aioimaplib import IMAP4_SSL, Response

from src.listener.parser import ParsedEmail, parse_raw_email

logger = logging.getLogger(__name__)

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
IDLE_TIMEOUT_SEC = 29 * 60  # Gmail drops IDLE after ~29 min; re-issue before that

_BACKOFF_BASE = 2
_BACKOFF_CAP = 300  # 5 minutes
_FETCH_BATCH = 25   # Max emails to process per cycle
_MAX_THREAD_MESSAGES = 3  # How many messages to include in thread reconstruction

_UIDNEXT_RE = re.compile(r"UIDNEXT\s+(\d+)", re.IGNORECASE)
_GM_THRID_RE = re.compile(r"X-GM-THRID\s+(\d+)", re.IGNORECASE)


def _make_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    return ctx


class ImapListener:
    def __init__(self, address: str, app_password: str) -> None:
        self._address = address
        self._app_password = app_password
        self._client: IMAP4_SSL | None = None
        self._backoff = _BACKOFF_BASE
        self._uid_watermark: int = 0

    # ── Watermark persistence ────────────────────────────────────────

    def _config_key(self) -> str:
        return f"imap_uid_watermark_{self._address}"

    async def _load_watermark(self) -> None:
        from src.db import client as db
        val = await db.get_config(self._config_key())
        if val is not None:
            self._uid_watermark = int(val)
            logger.info("Loaded UID watermark %d for %s",
                        self._uid_watermark, self._address)
        else:
            logger.info("No watermark for %s — will initialise on connect",
                        self._address)

    async def _save_watermark(self) -> None:
        from src.db import client as db
        await db.set_config(self._config_key(), str(self._uid_watermark))

    # ── Connection ───────────────────────────────────────────────────

    async def _connect(self) -> None:
        logger.info("Connecting to %s:%d (%s) …", IMAP_HOST, IMAP_PORT, self._address)
        self._client = IMAP4_SSL(
            host=IMAP_HOST, port=IMAP_PORT, ssl_context=_make_ssl_context()
        )
        await self._client.wait_hello_from_server()

        resp: Response = await self._client.login(
            self._address, self._app_password
        )
        if resp.result != "OK":
            raise ConnectionError(f"IMAP login failed: {resp}")

        resp = await self._client.select("INBOX")
        if resp.result != "OK":
            raise ConnectionError(f"IMAP select INBOX failed: {resp}")

        if self._uid_watermark == 0:
            uidnext = self._parse_uidnext(resp)
            if uidnext:
                self._uid_watermark = uidnext - 1
                await self._save_watermark()
                logger.info(
                    "Initialised UID watermark to %d for %s (all existing mail skipped)",
                    self._uid_watermark, self._address,
                )
            else:
                logger.warning("Could not parse UIDNEXT from SELECT for %s", self._address)

        self._backoff = _BACKOFF_BASE
        logger.info("IMAP connected and INBOX selected")

    @staticmethod
    def _parse_uidnext(resp: Response) -> int | None:
        """Extract UIDNEXT from a SELECT response."""
        for line in resp.lines:
            text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
            m = _UIDNEXT_RE.search(text)
            if m:
                return int(m.group(1))
        return None

    async def _disconnect(self) -> None:
        if self._client is not None:
            try:
                await self._client.logout()
            except Exception:
                pass
            self._client = None

    async def _idle_wait(self) -> bool:
        """Enter IDLE and wait for a new-mail notification."""
        assert self._client is not None
        idle_task = await self._client.idle_start(timeout=IDLE_TIMEOUT_SEC)

        msg = await self._client.wait_server_push()

        self._client.idle_done()
        await asyncio.wait_for(idle_task, timeout=10)

        for line in msg:
            if isinstance(line, bytes):
                line = line.decode(errors="replace")
            if "EXISTS" in str(line):
                return True
        return False

    # ── Fetch ────────────────────────────────────────────────────────

    async def _fetch_latest(self) -> list[ParsedEmail]:
        """Fetch unseen messages with UID > watermark."""
        assert self._client is not None

        search_start = self._uid_watermark + 1 if self._uid_watermark else 1
        resp = await self._client.search(f"UNSEEN UID {search_start}:*")
        if resp.result != "OK":
            logger.warning("SEARCH UNSEEN failed: %s", resp)
            return []

        raw_line = resp.lines[0]
        if isinstance(raw_line, bytes):
            raw_line = raw_line.decode()
        seq_nums = raw_line.strip().split()
        if not seq_nums:
            return []

        if len(seq_nums) > _FETCH_BATCH:
            logger.info("Found %d new unseen emails, processing newest %d",
                        len(seq_nums), _FETCH_BATCH)
            seq_nums = seq_nums[-_FETCH_BATCH:]

        logger.info("Fetching %d emails for %s", len(seq_nums), self._address)

        emails: list[ParsedEmail] = []
        highest_uid = self._uid_watermark

        for seq in seq_nums:
            fetch_resp = await self._client.fetch(seq, "(UID X-GM-THRID RFC822)")
            if fetch_resp.result != "OK":
                logger.warning("Failed to fetch seq %s", seq)
                continue

            uid = self._extract_uid(fetch_resp.lines)
            if uid is not None and uid <= self._uid_watermark:
                continue

            raw_body = self._extract_rfc822(fetch_resp.lines)
            if raw_body is None:
                logger.warning("No RFC822 body for seq %s (UID %s)", seq, uid)
                continue
            try:
                parsed = parse_raw_email(raw_body)
                parsed.account = self._address

                gm_thrid = self._extract_gm_thrid(fetch_resp.lines)
                if gm_thrid and uid is not None:
                    parsed.thread_context = await self._reconstruct_thread(
                        gm_thrid, uid, parsed,
                    )
                else:
                    parsed.thread_context = self._format_transcript(
                        [(uid or 0, parsed)]
                    )

                emails.append(parsed)
                if uid is not None and uid > highest_uid:
                    highest_uid = uid
                logger.info("Parsed email UID %s from %s: %s",
                            uid, parsed.sender, parsed.subject)
            except Exception:
                logger.exception("Failed to parse seq %s (UID %s)", seq, uid)

        if highest_uid > self._uid_watermark:
            self._uid_watermark = highest_uid
            await self._save_watermark()

        return emails

    @staticmethod
    def _extract_uid(lines: list) -> int | None:
        """Parse UID from a FETCH response like '1234 FETCH (UID 5678 ...)'."""
        uid_re = re.compile(r"UID\s+(\d+)", re.IGNORECASE)
        for line in lines:
            text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
            m = uid_re.search(text)
            if m:
                return int(m.group(1))
        return None

    @staticmethod
    def _extract_rfc822(lines: list) -> bytes | None:
        """Extract the RFC822 body from FETCH response lines.

        aioimaplib returns the IMAP metadata header as ``bytes`` and the
        RFC822 literal body as ``bytearray``.  Handle both, as well as the
        edge case where the body is inlined after the ``{size}`` header.
        """
        for part in lines:
            if isinstance(part, bytearray) and len(part) > 100:
                return bytes(part)
            if isinstance(part, bytes) and len(part) > 100:
                idx = part.find(b"\r\n")
                if idx != -1 and part[:idx].endswith(b"}"):
                    return part[idx + 2:]
                return part
        return None

    # ── Thread reconstruction (X-GM-THRID) ─────────────────────────

    @staticmethod
    def _extract_gm_thrid(lines: list) -> int | None:
        """Parse X-GM-THRID from a FETCH response."""
        for line in lines:
            text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
            m = _GM_THRID_RE.search(text)
            if m:
                return int(m.group(1))
        return None

    async def _reconstruct_thread(
        self,
        gm_thrid: int,
        current_uid: int,
        current_parsed: ParsedEmail,
    ) -> str:
        """Fetch recent messages sharing the same Gmail thread and build a
        chronological transcript of up to the last *_MAX_THREAD_MESSAGES*."""
        assert self._client is not None

        try:
            resp = await self._client.search(f"X-GM-THRID {gm_thrid}")
        except Exception:
            logger.debug("X-GM-THRID search failed", exc_info=True)
            return self._format_transcript([(current_uid, current_parsed)])

        if resp.result != "OK":
            logger.warning("X-GM-THRID search non-OK: %s", resp)
            return self._format_transcript([(current_uid, current_parsed)])

        raw_line = resp.lines[0]
        if isinstance(raw_line, bytes):
            raw_line = raw_line.decode()
        seq_nums = raw_line.strip().split()

        if len(seq_nums) <= 1:
            return self._format_transcript([(current_uid, current_parsed)])

        thread_msgs: list[tuple[int, ParsedEmail]] = []

        for seq in seq_nums:
            try:
                fetch_resp = await self._client.fetch(seq, "(UID RFC822)")
                if fetch_resp.result != "OK":
                    continue
                uid = self._extract_uid(fetch_resp.lines)
                if uid is None:
                    continue
                if uid == current_uid:
                    thread_msgs.append((uid, current_parsed))
                    continue

                raw_body = self._extract_rfc822(fetch_resp.lines)
                if raw_body is None:
                    continue
                parsed = parse_raw_email(raw_body)
                thread_msgs.append((uid, parsed))
            except Exception:
                logger.debug("Failed to fetch thread sibling seq %s", seq, exc_info=True)

        if not thread_msgs:
            return self._format_transcript([(current_uid, current_parsed)])

        thread_msgs.sort(key=lambda x: x[0])
        recent = thread_msgs[-_MAX_THREAD_MESSAGES:]

        logger.info(
            "Thread %d: reconstructed %d/%d messages",
            gm_thrid, len(recent), len(thread_msgs),
        )
        return self._format_transcript(recent)

    @staticmethod
    def _format_transcript(messages: list[tuple[int, ParsedEmail]]) -> str:
        """Format (uid, ParsedEmail) tuples into a readable thread transcript."""
        parts: list[str] = []
        for i, (_uid, msg) in enumerate(messages, 1):
            parts.append(
                f"--- Message {i} (Date: {msg.date}) ---\n"
                f"From: {msg.sender_name} <{msg.sender}>\n"
                f"{msg.body}"
            )
        return "\n\n".join(parts)

    # ── Main loop ────────────────────────────────────────────────────

    async def listen(self) -> AsyncGenerator[ParsedEmail, None]:
        """Infinite generator that yields new emails as they arrive."""
        await self._load_watermark()

        while True:
            try:
                await self._connect()

                for parsed in await self._fetch_latest():
                    yield parsed

                while True:
                    has_new = await self._idle_wait()
                    if has_new:
                        for parsed in await self._fetch_latest():
                            yield parsed

            except (ConnectionError, OSError, asyncio.TimeoutError) as exc:
                logger.warning("IMAP connection lost: %s — retrying in %ds",
                               exc, self._backoff)
                await self._disconnect()
                await asyncio.sleep(self._backoff)
                self._backoff = min(self._backoff * 2, _BACKOFF_CAP)

            except Exception:
                logger.exception("Unexpected IMAP error — retrying in %ds",
                                 self._backoff)
                await self._disconnect()
                await asyncio.sleep(self._backoff)
                self._backoff = min(self._backoff * 2, _BACKOFF_CAP)
