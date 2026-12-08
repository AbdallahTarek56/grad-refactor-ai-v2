"""Login sessions kept in sqlite, with CSRF tokens and expiry.

A session id is a random URL-safe token of SESSION_ID_BYTES bytes; each
session also gets its own CSRF token. A session ends SESSION_TTL after it was
created, or IDLE_TIMEOUT after it was last used, whichever comes first. A user
may hold at most MAX_SESSIONS_PER_USER sessions: logging in once more ends the
oldest one. Only the user who owns a session can end it. Times are passed in
by the caller and stored as "YYYY-MM-DD HH:MM:SS" text.
"""

from __future__ import annotations

import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

SESSION_ID_BYTES = 32
CSRF_BYTES = 16
SESSION_TTL = timedelta(hours=12)
IDLE_TIMEOUT = timedelta(minutes=30)
MAX_SESSIONS_PER_USER = 5
MAX_USER_LENGTH = 64
STAMP = "%Y-%m-%d %H:%M:%S"


@dataclass
class Session:
    id: str
    user: str
    csrf: str
    created: datetime
    last_seen: datetime

    def expires_at(self) -> datetime:
        """Return the moment the session ends: the earlier of the two limits."""
        return min(self.created + SESSION_TTL, self.last_seen + IDLE_TIMEOUT)


def _stamp(moment: datetime) -> str:
    return moment.strftime(STAMP)


def _row_to_session(row: tuple) -> Session:
    sid, user, csrf, created, last_seen = row
    return Session(sid, user, csrf, datetime.strptime(created, STAMP), datetime.strptime(last_seen, STAMP))


class SessionStore:
    """All login sessions of one application."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, user TEXT NOT NULL, "
            "csrf TEXT NOT NULL, created TEXT NOT NULL, last_seen TEXT NOT NULL)"
        )

    def _load(self, session_id: str) -> Session:
        row = self.conn.execute("SELECT id, user, csrf, created, last_seen FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            raise KeyError(session_id)
        return _row_to_session(row)

    def _delete(self, session_id: str) -> None:
        self.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.conn.commit()

    def sessions_for(self, user: str) -> list[Session]:
        """Return the user's sessions, oldest first (expired ones included)."""
        rows = self.conn.execute("SELECT id, user, csrf, created, last_seen FROM sessions WHERE user = ? ORDER BY created, rowid", (user,)).fetchall()
        return [_row_to_session(row) for row in rows]

    def create(self, user: str, now: datetime) -> Session:
        """Start a session for user at now and return it.

        Raises ValueError for an empty user name or one longer than
        MAX_USER_LENGTH. When the user already has MAX_SESSIONS_PER_USER
        sessions, the oldest ones are ended first.
        """
        if not user or not user.strip():
            raise ValueError("user name is empty")
        if len(user) > MAX_USER_LENGTH:
            raise ValueError("user name is too long")
        existing = self.sessions_for(user)
        for old in existing[: max(0, len(existing) - MAX_SESSIONS_PER_USER + 1)]:
            self._delete(old.id)
        session = Session(secrets.token_urlsafe(SESSION_ID_BYTES), user, secrets.token_urlsafe(CSRF_BYTES), now, now)
        self.conn.execute(
            "INSERT INTO sessions (id, user, csrf, created, last_seen) VALUES (?, ?, ?, ?, ?)",
            (session.id, session.user, session.csrf, _stamp(now), _stamp(now)),
        )
        self.conn.commit()
        return session

    def get(self, session_id: str, now: datetime) -> Session:
        """Return the live session with this id and mark it used at now.

        Raises KeyError for an unknown id and for an expired session (which
        is deleted).
        """
        session = self._load(session_id)
        if now >= session.expires_at():
            self._delete(session_id)
            raise KeyError(session_id)
        self.conn.execute("UPDATE sessions SET last_seen = ? WHERE id = ?", (_stamp(now), session_id))
        self.conn.commit()
        session.last_seen = now
        return session

    def check_csrf(self, session_id: str, token: str, now: datetime) -> bool:
        """Return True when token is the CSRF token of the live session.

        An unknown or expired session raises KeyError as in get(); a
        non-ASCII token is simply wrong.
        """
        session = self.get(session_id, now)
        if not token or not token.isascii():
            return False
        return hmac.compare_digest(session.csrf, token)

    def rotate_csrf(self, session_id: str, now: datetime) -> str:
        """Give the live session a new CSRF token and return it (KeyError as in get())."""
        session = self.get(session_id, now)
        session.csrf = secrets.token_urlsafe(CSRF_BYTES)
        self.conn.execute("UPDATE sessions SET csrf = ? WHERE id = ?", (session.csrf, session.id))
        self.conn.commit()
        return session.csrf

    def end(self, session_id: str, user: str) -> None:
        """End a session on behalf of user.

        Raises KeyError for an unknown id and PermissionError when the
        session belongs to someone else.
        """
        session = self._load(session_id)
        if session.user != user:
            raise PermissionError("a session can only be ended by its owner")
        self._delete(session_id)

    def end_all(self, user: str) -> int:
        """End every session of user and return how many there were."""
        cursor = self.conn.execute("DELETE FROM sessions WHERE user = ?", (user,))
        self.conn.commit()
        return cursor.rowcount

    def purge_expired(self, now: datetime) -> int:
        """Delete all sessions that have ended by now and return how many."""
        created_cutoff = _stamp(now - SESSION_TTL)
        seen_cutoff = _stamp(now - IDLE_TIMEOUT)
        cursor = self.conn.execute("DELETE FROM sessions WHERE created <= ? OR last_seen <= ?", (created_cutoff, seen_cutoff))
        self.conn.commit()
        return cursor.rowcount
