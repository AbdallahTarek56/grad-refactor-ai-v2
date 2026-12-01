"""Guestbook for a small website: visitors sign, moderators approve, pages render as HTML.

A visitor leaves a name (1..MAX_NAME characters), a message (1..MAX_MESSAGE
characters) and optionally a website, which must be an http or https URL
(scheme in ALLOWED_SCHEMES, at most MAX_URL characters). One IP address may
sign at most MAX_PER_HOUR times within any RATE_WINDOW. New entries are
hidden until a moderator approves them; moderators can also hide and delete
entries. The public page shows approved entries newest first, PAGE_SIZE per
page, with every visitor value HTML-escaped and website links marked
rel="nofollow ugc".
"""

from __future__ import annotations

import html
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

MAX_NAME = 40
MAX_MESSAGE = 1000
MAX_URL = 200
MAX_PER_HOUR = 3
RATE_WINDOW = timedelta(hours=1)
PAGE_SIZE = 10
ALLOWED_SCHEMES = ("http", "https")

SCHEMA = """
CREATE TABLE entries (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    message TEXT NOT NULL,
    website TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL,
    created_at TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0
);
"""


def check_website(url: str) -> str:
    """Return url stripped, or "" for an empty one.

    Raises ValueError when it is longer than MAX_URL, its scheme is not in
    ALLOWED_SCHEMES or it has no host.
    """
    cleaned = url.strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_URL:
        raise ValueError("website address is too long")
    parts = urlsplit(cleaned)
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError(f"website must use http or https, not {parts.scheme!r}")
    if not parts.netloc:
        raise ValueError("website needs a host")
    return cleaned


@dataclass
class Entry:
    id: int
    name: str
    message: str
    website: str
    created_at: datetime
    approved: bool


def render_entry(entry: Entry) -> str:
    """Return one entry as an HTML <li>; every value is escaped and newlines become <br>."""
    name = html.escape(entry.name)
    if entry.website:
        name = f'<a href="{html.escape(entry.website)}" rel="nofollow ugc">{name}</a>'
    message = html.escape(entry.message).replace("\n", "<br>")
    stamp = entry.created_at.strftime("%Y-%m-%d %H:%M")
    return f'<li id="entry-{entry.id}"><b>{name}</b> <time>{stamp}</time><p>{message}</p></li>'


class Guestbook:
    """Entries in one sqlite database and the set of moderator user names."""

    def __init__(self, moderators: set[str], path: str = ":memory:") -> None:
        self.moderators = set(moderators)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def _require_moderator(self, user: str) -> None:
        if user not in self.moderators:
            raise PermissionError(f"{user!r} is not a moderator")

    def _entries(self, rows: list[tuple]) -> list[Entry]:
        return [Entry(r[0], r[1], r[2], r[3], datetime.fromisoformat(r[4]), bool(r[5])) for r in rows]

    def recent_count(self, ip: str, now: datetime) -> int:
        """Return how many entries ip signed after now - RATE_WINDOW."""
        since = (now - RATE_WINDOW).isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM entries WHERE ip = ? AND created_at > ?", (ip, since)
        ).fetchone()
        return row[0]

    def sign(self, name: str, message: str, ip: str, now: datetime, website: str = "") -> int:
        """Store a new, unapproved entry and return its id.

        Raises ValueError for an empty or too long name or message, an invalid
        website (see check_website), or when ip already signed MAX_PER_HOUR
        times within RATE_WINDOW.
        """
        name, message = name.strip(), message.strip()
        if not name or len(name) > MAX_NAME:
            raise ValueError("name is empty or too long")
        if not message or len(message) > MAX_MESSAGE:
            raise ValueError("message is empty or too long")
        site = check_website(website)
        if self.recent_count(ip, now) >= MAX_PER_HOUR:
            raise ValueError("too many entries from this address, try again later")
        stamp = now.isoformat()
        cursor = self.conn.execute(
            "INSERT INTO entries (name, message, website, ip, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, message, site, ip, stamp),
        )
        return cursor.lastrowid

    def pending(self, user: str) -> list[Entry]:
        """Return the unapproved entries, oldest first. Raises PermissionError for non-moderators."""
        self._require_moderator(user)
        rows = self.conn.execute(
            "SELECT id, name, message, website, created_at, approved FROM entries WHERE approved = 0 ORDER BY id"
        ).fetchall()
        return self._entries(rows)

    def set_approved(self, user: str, entry_id: int, approved: bool) -> None:
        """Approve (or hide again) an entry.

        Raises PermissionError for non-moderators and KeyError for an unknown id.
        """
        self._require_moderator(user)
        flag = int(approved)
        cursor = self.conn.execute("UPDATE entries SET approved = ? WHERE id = ?", (flag, entry_id))
        if cursor.rowcount == 0:
            raise KeyError(entry_id)

    def delete(self, user: str, entry_id: int) -> None:
        """Delete an entry. Raises PermissionError for non-moderators and KeyError for an unknown id."""
        self._require_moderator(user)
        cursor = self.conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        if cursor.rowcount == 0:
            raise KeyError(entry_id)

    def public_entries(self, page: int = 1) -> list[Entry]:
        """Return one page (1-based) of approved entries, newest first; ValueError when page < 1."""
        if page < 1:
            raise ValueError("pages start at 1")
        offset = (page - 1) * PAGE_SIZE
        rows = self.conn.execute(
            "SELECT id, name, message, website, created_at, approved FROM entries WHERE approved = 1 ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (PAGE_SIZE, offset),
        ).fetchall()
        return self._entries(rows)

    def render_page(self, page: int = 1) -> str:
        """Return the HTML list for one public page, or a placeholder paragraph when it is empty."""
        entries = self.public_entries(page)
        if not entries:
            return '<p class="empty">No entries yet.</p>'
        items = "\n".join(render_entry(entry) for entry in entries)
        return f'<ul class="guestbook">\n{items}\n</ul>'
