"""Password login with failed-attempt lockout, backed by sqlite.

Passwords are stored as PBKDF2-HMAC-SHA256 hashes with a per-user random salt
and compared in constant time. After MAX_FAILED wrong passwords in a row an
account is locked for LOCKOUT; a successful login resets the counter. Unknown
users and wrong passwords give the same error so usernames cannot be probed.
A successful login returns a random session id valid for SESSION_TTL.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

HASH_ITERATIONS = 60_000
SALT_BYTES = 16
SESSION_BYTES = 32
MAX_FAILED = 5
LOCKOUT = timedelta(minutes=15)
SESSION_TTL = timedelta(hours=8)
MIN_PASSWORD, MAX_PASSWORD = 10, 128
MAX_USERNAME = 40
LOGIN_FAILED = "wrong username or password"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, salt TEXT NOT NULL, pw_hash TEXT NOT NULL,
    failed INTEGER NOT NULL DEFAULT 0, locked_until TEXT
);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, username TEXT NOT NULL, expires TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Account:
    username: str
    failed: int
    locked_until: datetime | None


def hash_password(password: str, salt: str) -> str:
    """Return the hex PBKDF2-HMAC-SHA256 hash of password with salt (HASH_ITERATIONS rounds)."""
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), HASH_ITERATIONS)
    return digest.hex()


def check_password_rules(password: str) -> None:
    """Raise ValueError unless password has MIN_PASSWORD..MAX_PASSWORD characters and is not all digits."""
    if len(password) < MIN_PASSWORD:
        raise ValueError("password is too short")
    if len(password) > MAX_PASSWORD:
        raise ValueError("password is too long")
    if password.isdigit():
        raise ValueError("password cannot be only digits")


class LoginService:
    """Accounts, logins and sessions in one sqlite database."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def register(self, username: str, password: str) -> None:
        """Create an account with a fresh salt.

        Raises ValueError for an empty or too long username, a password that
        breaks check_password_rules() or a username that is already taken.
        """
        if not username or len(username) > MAX_USERNAME:
            raise ValueError("username must be 1 to 40 characters")
        check_password_rules(password)
        salt = secrets.token_hex(SALT_BYTES)
        pw_hash = hash_password(password, salt)
        try:
            self.conn.execute("INSERT INTO users (username, salt, pw_hash) VALUES (?, ?, ?)", (username, salt, pw_hash))
        except sqlite3.IntegrityError:
            raise ValueError(f"username {username!r} is taken") from None

    def account(self, username: str) -> Account:
        """Return the lockout state of an account; KeyError for an unknown username."""
        row = self.conn.execute("SELECT failed, locked_until FROM users WHERE username = ?", (username,)).fetchone()
        if row is None:
            raise KeyError(username)
        locked = datetime.fromisoformat(row[1]) if row[1] else None
        return Account(username, row[0], locked)

    def _verify(self, username: str, password: str) -> bool:
        row = self.conn.execute("SELECT salt, pw_hash FROM users WHERE username = ?", (username,)).fetchone()
        if row is None:
            hash_password(password, "0" * SALT_BYTES)
            return False
        return hmac.compare_digest(hash_password(password, row[0]), row[1])

    def _record_failure(self, username: str, now: datetime) -> None:
        failed = self.account(username).failed + 1
        locked_until = None
        if failed >= MAX_FAILED:
            failed, locked_until = 0, (now + LOCKOUT).isoformat()
        self.conn.execute("UPDATE users SET failed = ?, locked_until = ? WHERE username = ?", (failed, locked_until, username))

    def is_locked(self, username: str, now: datetime) -> bool:
        """Return True while the account is locked at now; unknown users are never locked."""
        try:
            locked_until = self.account(username).locked_until
        except KeyError:
            return False
        return locked_until is not None and now < locked_until

    def login(self, username: str, password: str, now: datetime) -> str:
        """Check a password and return a new session id.

        Raises PermissionError while the account is locked (even for the right
        password) and ValueError(LOGIN_FAILED) for an unknown user or a wrong
        password; a wrong password counts towards the lockout.
        """
        if self.is_locked(username, now):
            raise PermissionError("account is locked, try again later")
        if not self._verify(username, password):
            if self.is_known(username):
                self._record_failure(username, now)
            raise ValueError(LOGIN_FAILED)
        self.conn.execute("UPDATE users SET failed = 0, locked_until = NULL WHERE username = ?", (username,))
        token = secrets.token_urlsafe(SESSION_BYTES)
        expires = (now + SESSION_TTL).isoformat()
        self.conn.execute("INSERT INTO sessions (token, username, expires) VALUES (?, ?, ?)", (token, username, expires))
        return token

    def is_known(self, username: str) -> bool:
        """Return True when an account with this username exists."""
        row = self.conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        return row is not None

    def session_user(self, token: str, now: datetime) -> str:
        """Return the username of a session; KeyError for an unknown or expired token."""
        row = self.conn.execute("SELECT username, expires FROM sessions WHERE token = ?", (token,)).fetchone()
        if row is None or now >= datetime.fromisoformat(row[1]):
            raise KeyError("no such session")
        return row[0]

    def change_password(self, username: str, old: str, new: str, now: datetime) -> None:
        """Replace a password after checking the old one, and end all sessions of the user.

        Raises the same errors as login() for the old password and ValueError
        when the new one breaks check_password_rules().
        """
        self.login(username, old, now)
        check_password_rules(new)
        salt = secrets.token_hex(SALT_BYTES)
        pw_hash = hash_password(new, salt)
        self.conn.execute("UPDATE users SET salt = ?, pw_hash = ? WHERE username = ?", (salt, pw_hash, username))
        self.conn.execute("DELETE FROM sessions WHERE username = ?", (username,))
