"""Chat rooms: private rooms with invite codes, members, messages and an HTML transcript.

Whoever creates a room owns it and is its first member. Others join with the room's invite
code, which the owner can rotate at any time (old codes stop working). Only members can
post or read; a member may delete their own messages and the owner may delete any. A room
holds at most MAX_MEMBERS members. Room names are 1 to MAX_ROOM_NAME characters, message
bodies 1 to MAX_MESSAGE characters. Transcripts escape every user-written value.
"""

from __future__ import annotations

import hmac
import html
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime

INVITE_BYTES = 12
MAX_ROOM_NAME = 50
MAX_MESSAGE = 1000
MAX_MEMBERS = 100
PAGE_SIZE = 50

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS rooms (id INTEGER PRIMARY KEY, name TEXT, owner TEXT, invite TEXT);"
    "CREATE TABLE IF NOT EXISTS members (room_id INTEGER, user TEXT, PRIMARY KEY (room_id, user));"
    "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, room_id INTEGER, author TEXT,"
    " body TEXT, sent_at TEXT);"
)


@dataclass(frozen=True)
class Message:
    id: int
    author: str
    body: str
    sent_at: datetime


class ChatServer:
    """Rooms, members and messages stored in SQLite."""

    def __init__(self, db: str = ":memory:") -> None:
        self.conn = sqlite3.connect(db)
        self.conn.executescript(SCHEMA)

    def _room(self, room_id: int) -> tuple[str, str, str]:
        row = self.conn.execute("SELECT name, owner, invite FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if row is None:
            raise KeyError(f"no room {room_id}")
        return row

    def _is_member(self, room_id: int, user: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM members WHERE room_id = ? AND user = ?", (room_id, user))
        return row.fetchone() is not None

    def _require_member(self, room_id: int, user: str) -> None:
        self._room(room_id)
        if not self._is_member(room_id, user):
            raise PermissionError("you are not a member of this room")

    def create_room(self, owner: str, name: str) -> tuple[int, str]:
        """Create a room owned by owner and return (room id, invite code).

        An empty owner or a name that is blank or longer than MAX_ROOM_NAME raises ValueError.
        """
        name = name.strip()
        if not owner:
            raise ValueError("owner is required")
        if not name or len(name) > MAX_ROOM_NAME:
            raise ValueError(f"room name must be 1 to {MAX_ROOM_NAME} characters")
        invite = secrets.token_urlsafe(INVITE_BYTES)
        cursor = self.conn.execute("INSERT INTO rooms (name, owner, invite) VALUES (?, ?, ?)", (name, owner, invite))
        room_id = int(cursor.lastrowid)
        self.conn.execute("INSERT INTO members (room_id, user) VALUES (?, ?)", (room_id, owner))
        return room_id, invite

    def join(self, room_id: int, user: str, invite: str) -> None:
        """Add user to the room when invite matches its current code.

        A wrong code raises PermissionError, a full room ValueError, an unknown room KeyError.
        Joining twice changes nothing.
        """
        _, _, current = self._room(room_id)
        if not hmac.compare_digest(invite.encode(), current.encode()):
            raise PermissionError("invalid invite code")
        if self._is_member(room_id, user):
            return
        count = self.conn.execute("SELECT COUNT(*) FROM members WHERE room_id = ?", (room_id,)).fetchone()[0]
        if count >= MAX_MEMBERS:
            raise ValueError("room is full")
        self.conn.execute("INSERT INTO members (room_id, user) VALUES (?, ?)", (room_id, user))

    def members(self, room_id: int, user: str) -> list[str]:
        """Return the members of a room sorted by name; only members may ask (PermissionError)."""
        self._require_member(room_id, user)
        rows = self.conn.execute("SELECT user FROM members WHERE room_id = ? ORDER BY user", (room_id,))
        return [row[0] for row in rows]

    def rotate_invite(self, room_id: int, user: str) -> str:
        """Replace the room's invite code and return the new one; only the owner may (PermissionError)."""
        _, owner, _ = self._room(room_id)
        if user != owner:
            raise PermissionError("only the room owner can change the invite code")
        invite = secrets.token_urlsafe(INVITE_BYTES)
        self.conn.execute("UPDATE rooms SET invite = ? WHERE id = ?", (invite, room_id))
        return invite

    def post(self, room_id: int, author: str, body: str, now: datetime) -> int:
        """Store a message from a member and return its id.

        Non-members get PermissionError; a blank body or one longer than MAX_MESSAGE ValueError.
        """
        self._require_member(room_id, author)
        if not body.strip():
            raise ValueError("message is empty")
        if len(body) > MAX_MESSAGE:
            raise ValueError(f"message is longer than {MAX_MESSAGE} characters")
        sent_at = now.isoformat()
        cursor = self.conn.execute(
            "INSERT INTO messages (room_id, author, body, sent_at) VALUES (?, ?, ?, ?)", (room_id, author, body, sent_at)
        )
        return int(cursor.lastrowid)

    def history(self, room_id: int, user: str, before_id: int | None = None) -> list[Message]:
        """Return up to PAGE_SIZE messages older than before_id (all when None), oldest first; members only."""
        self._require_member(room_id, user)
        before = before_id if before_id is not None else 2**62
        rows = self.conn.execute(
            "SELECT id, author, body, sent_at FROM messages WHERE room_id = ? AND id < ? ORDER BY id DESC LIMIT ?",
            (room_id, before, PAGE_SIZE),
        )
        return [Message(i, a, b, datetime.fromisoformat(t)) for i, a, b, t in reversed(rows.fetchall())]

    def delete_message(self, room_id: int, user: str, message_id: int) -> None:
        """Delete a message; its author or the room owner may, others get PermissionError (KeyError if unknown)."""
        _, owner, _ = self._room(room_id)
        row = self.conn.execute(
            "SELECT author FROM messages WHERE id = ? AND room_id = ?", (message_id, room_id)
        ).fetchone()
        if row is None:
            raise KeyError(f"no message {message_id}")
        if user not in (row[0], owner):
            raise PermissionError("you can only delete your own messages")
        self.conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))

    def transcript_html(self, room_id: int, user: str) -> str:
        """Return the room name and its latest messages as HTML, every user value escaped; members only."""
        name, _, _ = self._room(room_id)
        lines = [
            f'<li><time>{m.sent_at:%H:%M}</time> <b>{html.escape(m.author)}</b>: {html.escape(m.body)}</li>'
            for m in self.history(room_id, user)
        ]
        return f"<h2>{html.escape(name)}</h2><ul>{''.join(lines)}</ul>"
