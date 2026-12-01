"""One-time SMS codes for sign-in and other sensitive actions.

A code has CODE_DIGITS digits drawn with `secrets` and is valid for CODE_TTL. Only an HMAC
of the code is stored, never the code itself. A phone number (E.164, "+" and 8-15 digits)
has at most one pending code per purpose: requesting a new one replaces the old one. A new
code may be sent at most once per RESEND_GAP and at most MAX_SENDS_PER_HOUR times per hour
for one number. Each pending code allows MAX_ATTEMPTS wrong guesses; after that it is
locked and every check raises PermissionError until a new code is requested. Every sent
message is kept in an SQLite log.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta

CODE_DIGITS = 6
CODE_TTL = timedelta(minutes=5)
RESEND_GAP = timedelta(seconds=60)
MAX_SENDS_PER_HOUR = 5
MAX_ATTEMPTS = 3
MAX_PURPOSE = 40
PHONE_RE = re.compile(r"\+[1-9][0-9]{7,14}")

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS pending (phone TEXT, purpose TEXT, code_hash TEXT,"
    " expires_at TEXT, attempts INTEGER, PRIMARY KEY (phone, purpose));"
    "CREATE TABLE IF NOT EXISTS sms_log (id INTEGER PRIMARY KEY, phone TEXT, purpose TEXT,"
    " body TEXT, sent_at TEXT);"
)


def normalize_phone(phone: str) -> str:
    """Return phone without spaces, dashes and parentheses; ValueError unless it is E.164."""
    cleaned = re.sub(r"[\s()-]", "", phone)
    if not PHONE_RE.fullmatch(cleaned):
        raise ValueError(f"{phone!r} is not an international phone number")
    return cleaned


def _check_purpose(purpose: str) -> str:
    if not purpose.strip():
        raise ValueError("purpose is required")
    if len(purpose) > MAX_PURPOSE:
        raise ValueError(f"purpose is longer than {MAX_PURPOSE} characters")
    return purpose


class OtpService:
    """Issues and checks SMS codes; messages go out through the injected sender(phone, body)."""

    def __init__(self, key: bytes, sender: Callable[[str, str], None], db: str = ":memory:") -> None:
        if len(key) < 16:
            raise ValueError("key must be at least 16 bytes")
        self.key = key
        self.sender = sender
        self.conn = sqlite3.connect(db)
        self.conn.executescript(SCHEMA)

    def _digest(self, phone: str, purpose: str, code: str) -> str:
        message = f"{phone}|{purpose}|{code}".encode()
        return hmac.new(self.key, message, hashlib.sha256).hexdigest()

    def _sent_since(self, phone: str, since: datetime) -> list[str]:
        start = since.isoformat()
        rows = self.conn.execute(
            "SELECT sent_at FROM sms_log WHERE phone = ? AND sent_at > ? ORDER BY sent_at", (phone, start)
        )
        return [row[0] for row in rows]

    def request_code(self, phone: str, purpose: str, now: datetime) -> datetime:
        """Send a fresh code to phone for purpose and return when it expires.

        Invalid phone or purpose raises ValueError. Sending again within RESEND_GAP of the
        last message, or more than MAX_SENDS_PER_HOUR times in the past hour, raises
        PermissionError and sends nothing.
        """
        phone, purpose = normalize_phone(phone), _check_purpose(purpose)
        recent = self._sent_since(phone, now - timedelta(hours=1))
        if len(recent) >= MAX_SENDS_PER_HOUR:
            raise PermissionError("too many codes sent to this number, try again later")
        if recent and datetime.fromisoformat(recent[-1]) >= now - RESEND_GAP:
            raise PermissionError("wait a minute before asking for another code")
        code = f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}"
        expires = now + CODE_TTL
        code_hash, expires_at, sent_at = self._digest(phone, purpose, code), expires.isoformat(), now.isoformat()
        self.conn.execute(
            "INSERT OR REPLACE INTO pending (phone, purpose, code_hash, expires_at, attempts) VALUES (?, ?, ?, ?, 0)",
            (phone, purpose, code_hash, expires_at),
        )
        body = f"Your code is {code}. It expires in {CODE_TTL.seconds // 60} minutes."
        self.sender(phone, body)
        self.conn.execute(
            "INSERT INTO sms_log (phone, purpose, body, sent_at) VALUES (?, ?, ?, ?)",
            (phone, purpose, body, sent_at),
        )
        return expires

    def verify(self, phone: str, purpose: str, code: str, now: datetime) -> bool:
        """Check a code; True consumes it, False counts a wrong guess.

        No pending code raises KeyError, an expired one ValueError (and is removed). After
        MAX_ATTEMPTS wrong guesses every check raises PermissionError.
        """
        phone = normalize_phone(phone)
        row = self.conn.execute(
            "SELECT code_hash, expires_at, attempts FROM pending WHERE phone = ? AND purpose = ?", (phone, purpose)
        ).fetchone()
        if row is None:
            raise KeyError("no code was requested")
        code_hash, expires_at, attempts = row
        if attempts >= MAX_ATTEMPTS:
            raise PermissionError("too many wrong codes, request a new one")
        if now > datetime.fromisoformat(expires_at):
            self.cancel(phone, purpose)
            raise ValueError("code has expired")
        if hmac.compare_digest(code_hash, self._digest(phone, purpose, code.strip())):
            self.cancel(phone, purpose)
            return True
        self.conn.execute(
            "UPDATE pending SET attempts = attempts + 1 WHERE phone = ? AND purpose = ?", (phone, purpose)
        )
        return False

    def cancel(self, phone: str, purpose: str) -> None:
        """Forget the pending code for phone and purpose (no error when there is none)."""
        phone = normalize_phone(phone)
        self.conn.execute("DELETE FROM pending WHERE phone = ? AND purpose = ?", (phone, purpose))

    def attempts_left(self, phone: str, purpose: str) -> int:
        """Return how many wrong guesses the pending code still allows; KeyError if none is pending."""
        phone = normalize_phone(phone)
        row = self.conn.execute("SELECT attempts FROM pending WHERE phone = ? AND purpose = ?", (phone, purpose)).fetchone()
        if row is None:
            raise KeyError("no code was requested")
        return max(MAX_ATTEMPTS - row[0], 0)

    def message_log(self, phone: str) -> list[tuple[str, str, datetime]]:
        """Return (purpose, body, sent_at) of every message sent to phone, oldest first."""
        phone = normalize_phone(phone)
        rows = self.conn.execute("SELECT purpose, body, sent_at FROM sms_log WHERE phone = ? ORDER BY id", (phone,))
        return [(purpose, body, datetime.fromisoformat(sent)) for purpose, body, sent in rows]
