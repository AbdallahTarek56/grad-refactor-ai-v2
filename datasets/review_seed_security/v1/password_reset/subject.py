"""Password reset for a small user table kept in sqlite.

Users register with an email and a password of MIN_PASSWORD..MAX_PASSWORD
characters; only a salted PBKDF2 hash is stored. A reset request creates a
code of CODE_LENGTH characters from an alphabet without look-alike characters
(no 0/O, no 1/I). Only the SHA-256 of the code is stored, it is valid for
CODE_TTL (up to and including the expiry moment), and a new request replaces
the old code. Codes are compared case-insensitively. After MAX_ATTEMPTS wrong
guesses the code is locked and a new one must be requested. A successful
reset changes the password and deletes the code.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

CODE_LENGTH = 8
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_TTL = timedelta(minutes=15)
MAX_ATTEMPTS = 5
MIN_PASSWORD = 10
MAX_PASSWORD = 128
SALT_BYTES = 16
HASH_ROUNDS = 20_000

SCHEMA = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE reset_codes (
    user_id INTEGER PRIMARY KEY,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);
"""


def normalize_email(email: str) -> str:
    """Return the email stripped and lower-cased.

    Raises ValueError unless it holds exactly one '@' with text on both sides.
    """
    cleaned = email.strip().lower()
    local, sep, domain = cleaned.partition("@")
    if not sep or not local or not domain:
        raise ValueError(f"invalid email {email!r}")
    if "@" in domain:
        raise ValueError(f"invalid email {email!r}")
    return cleaned


def hash_password(password: str, salt: bytes) -> str:
    """Return the hex PBKDF2-HMAC-SHA256 digest of password with salt (HASH_ROUNDS rounds)."""
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, HASH_ROUNDS).hex()


def make_reset_code() -> str:
    """Return a new random code of CODE_LENGTH characters taken from CODE_ALPHABET."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def _code_digest(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


def _salted_hash(password: str) -> tuple[str, str]:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password must have at least {MIN_PASSWORD} characters")
    if len(password) > MAX_PASSWORD:
        raise ValueError(f"password must have at most {MAX_PASSWORD} characters")
    salt = secrets.token_hex(SALT_BYTES)
    return salt, hash_password(password, bytes.fromhex(salt))


@dataclass
class ResetCode:
    """A code as handed to the mail sender; the plain code itself is never stored."""

    email: str
    code: str
    expires_at: datetime


class PasswordResetService:
    """Users and their pending reset codes in one sqlite database."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def _user_id(self, email: str) -> int:
        address = normalize_email(email)
        row = self.conn.execute("SELECT id FROM users WHERE email = ?", (address,)).fetchone()
        if row is None:
            raise KeyError(address)
        return row[0]

    def register(self, email: str, password: str) -> int:
        """Create a user and return its id.

        Raises ValueError for an invalid email, a password outside
        MIN_PASSWORD..MAX_PASSWORD characters, or an email already registered
        (emails are compared after normalize_email).
        """
        address = normalize_email(email)
        salt, digest = _salted_hash(password)
        try:
            cursor = self.conn.execute(
                "INSERT INTO users (email, salt, password_hash) VALUES (?, ?, ?)",
                (address, salt, digest),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError(f"{address} is already registered") from error
        return cursor.lastrowid

    def check_password(self, email: str, password: str) -> bool:
        """Return True when password matches the stored hash for email.

        An unknown email returns False, the same answer as a wrong password.
        """
        address = email.strip().lower()
        row = self.conn.execute(
            "SELECT salt, password_hash FROM users WHERE email = ?", (address,)
        ).fetchone()
        if row is None:
            return False
        salt, stored = row
        return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)

    def request_reset(self, email: str, now: datetime) -> ResetCode:
        """Create a reset code for email, valid until now + CODE_TTL, and return it.

        A previous code of the same user is replaced and its attempts are reset.
        Raises ValueError for an invalid email and KeyError for an unknown one.
        """
        user_id = self._user_id(email)
        code = make_reset_code()
        expires_at = now + CODE_TTL
        digest, stamp = _code_digest(code), expires_at.isoformat()
        self.conn.execute(
            "INSERT OR REPLACE INTO reset_codes (user_id, code_hash, expires_at, attempts) VALUES (?, ?, ?, 0)",
            (user_id, digest, stamp),
        )
        return ResetCode(normalize_email(email), code, expires_at)

    def _pending(self, user_id: int) -> tuple[str, datetime, int]:
        row = self.conn.execute(
            "SELECT code_hash, expires_at, attempts FROM reset_codes WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            raise KeyError("no reset was requested")
        return row[0], datetime.fromisoformat(row[1]), row[2]

    def confirm_reset(self, email: str, code: str, new_password: str, now: datetime) -> None:
        """Set new_password when code is the pending reset code for email.

        Raises KeyError for an unknown email or when no reset is pending,
        PermissionError once MAX_ATTEMPTS wrong codes were tried, and
        ValueError for an expired code, a wrong code (which counts as an
        attempt) or a new password of the wrong length. Success deletes the code.
        """
        salt, new_hash = _salted_hash(new_password)
        user_id = self._user_id(email)
        digest, expires_at, attempts = self._pending(user_id)
        if attempts >= MAX_ATTEMPTS:
            raise PermissionError("too many wrong codes, request a new one")
        if now > expires_at:
            raise ValueError("reset code has expired")
        if not hmac.compare_digest(_code_digest(code), digest):
            self.conn.execute(
                "UPDATE reset_codes SET attempts = attempts + 1 WHERE user_id = ?", (user_id,)
            )
            raise ValueError("wrong reset code")
        self.conn.execute(
            "UPDATE users SET salt = ?, password_hash = ? WHERE id = ?", (salt, new_hash, user_id)
        )
        self.conn.execute("DELETE FROM reset_codes WHERE user_id = ?", (user_id,))

    def has_pending(self, email: str, now: datetime) -> bool:
        """Return True when email has an unexpired, unlocked reset code at now (ValueError for an invalid email)."""
        try:
            _, expires_at, attempts = self._pending(self._user_id(email))
        except KeyError:
            return False
        return now <= expires_at and attempts < MAX_ATTEMPTS

    def purge_expired(self, now: datetime) -> int:
        """Delete every reset code that expired before now and return how many were deleted."""
        stamp = now.isoformat()
        cursor = self.conn.execute("DELETE FROM reset_codes WHERE expires_at < ?", (stamp,))
        return cursor.rowcount
