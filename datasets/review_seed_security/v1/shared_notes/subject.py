"""Shared notes: notes in sqlite that their owner can share with other users.

Every note has one owner. The owner can grant another user the "editor" role
(may read and change the body) or the "viewer" role (may only read). Only the
owner can share, unshare, rename or delete a note. Titles are at most MAX_TITLE
characters and bodies at most MAX_BODY. Notes can be shown as an HTML preview in
which every user-written value is escaped.
"""

from __future__ import annotations

import html
import sqlite3
from dataclasses import dataclass

MAX_TITLE = 120
MAX_BODY = 20_000
MAX_SHARES = 25
ROLES = ("editor", "viewer")
WRITE_ROLES = ("owner", "editor")

SCHEMA = """
CREATE TABLE notes (id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE shares (note_id INTEGER NOT NULL, user TEXT NOT NULL, role TEXT NOT NULL, PRIMARY KEY (note_id, user));
"""


@dataclass(frozen=True)
class Note:
    id: int
    owner: str
    title: str
    body: str


def _check_text(title: str, body: str) -> None:
    if not title.strip():
        raise ValueError("title is empty")
    if len(title) > MAX_TITLE:
        raise ValueError("title is too long")
    if len(body) > MAX_BODY:
        raise ValueError("body is too long")


class NoteBook:
    """All notes and their shares in one sqlite database."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def _note(self, note_id: int) -> Note:
        row = self.conn.execute("SELECT id, owner, title, body FROM notes WHERE id = ?", (note_id,)).fetchone()
        if row is None:
            raise KeyError(note_id)
        return Note(*row)

    def role_of(self, user: str, note_id: int) -> str | None:
        """Return "owner", "editor", "viewer" or None for user on a note; KeyError for an unknown note."""
        note = self._note(note_id)
        if note.owner == user:
            return "owner"
        row = self.conn.execute("SELECT role FROM shares WHERE note_id = ? AND user = ?", (note_id, user)).fetchone()
        return row[0] if row else None

    def create(self, owner: str, title: str, body: str = "") -> int:
        """Create a note owned by owner and return its id; ValueError for bad title or body."""
        _check_text(title, body)
        cursor = self.conn.execute("INSERT INTO notes (owner, title, body) VALUES (?, ?, ?)", (owner, title, body))
        return cursor.lastrowid

    def read(self, user: str, note_id: int) -> Note:
        """Return a note the user owns or was shared; PermissionError otherwise."""
        if self.role_of(user, note_id) is None:
            raise PermissionError("note is not shared with you")
        return self._note(note_id)

    def update_body(self, user: str, note_id: int, body: str) -> None:
        """Replace the body of a note; owner or editor only (PermissionError), ValueError when too long."""
        if self.role_of(user, note_id) not in WRITE_ROLES:
            raise PermissionError("only the owner or an editor can change a note")
        if len(body) > MAX_BODY:
            raise ValueError("body is too long")
        self.conn.execute("UPDATE notes SET body = ? WHERE id = ?", (body, note_id))

    def rename(self, user: str, note_id: int, title: str) -> None:
        """Change the title of a note; owner only (PermissionError), ValueError for a bad title."""
        note = self._note(note_id)
        if note.owner != user:
            raise PermissionError("only the owner can rename a note")
        _check_text(title, note.body)
        self.conn.execute("UPDATE notes SET title = ? WHERE id = ?", (title, note_id))

    def share(self, actor: str, note_id: int, user: str, role: str) -> None:
        """Give user a role on a note, replacing any earlier role.

        Raises PermissionError when actor is not the owner, ValueError for an
        unknown role, for sharing with the owner or past MAX_SHARES users.
        """
        note = self._note(note_id)
        if note.owner != actor:
            raise PermissionError("only the owner can share a note")
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r}")
        if user == note.owner:
            raise ValueError("the owner already has full access")
        if len(self.shared_with(actor, note_id)) >= MAX_SHARES and self.role_of(user, note_id) is None:
            raise ValueError("note is shared with too many users")
        self.conn.execute("INSERT OR REPLACE INTO shares (note_id, user, role) VALUES (?, ?, ?)", (note_id, user, role))

    def unshare(self, actor: str, note_id: int, user: str) -> bool:
        """Remove user's role on a note; return False when there was none. Owner only."""
        if self._note(note_id).owner != actor:
            raise PermissionError("only the owner can unshare a note")
        cursor = self.conn.execute("DELETE FROM shares WHERE note_id = ? AND user = ?", (note_id, user))
        return cursor.rowcount > 0

    def shared_with(self, actor: str, note_id: int) -> dict[str, str]:
        """Return {user: role} for a note; only its owner may ask (PermissionError)."""
        if self._note(note_id).owner != actor:
            raise PermissionError("only the owner can list shares")
        rows = self.conn.execute("SELECT user, role FROM shares WHERE note_id = ? ORDER BY user", (note_id,))
        return dict(rows.fetchall())

    def delete(self, user: str, note_id: int) -> None:
        """Delete a note and its shares; owner only (PermissionError)."""
        if self._note(note_id).owner != user:
            raise PermissionError("only the owner can delete a note")
        self.conn.execute("DELETE FROM shares WHERE note_id = ?", (note_id,))
        self.conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))

    def find(self, user: str, title: str) -> Note:
        """Return the note of user with exactly this title; KeyError when there is none."""
        row = self.conn.execute("SELECT id, owner, title, body FROM notes WHERE owner = ? AND title = ?", (user, title)).fetchone()
        if row is None:
            raise KeyError(title)
        return Note(*row)

    def visible_to(self, user: str) -> list[Note]:
        """Return the notes user owns or was shared, ordered by id."""
        rows = self.conn.execute(
            "SELECT id, owner, title, body FROM notes WHERE owner = ? OR id IN (SELECT note_id FROM shares WHERE user = ?) ORDER BY id",
            (user, user),
        )
        return [Note(*row) for row in rows]

    def render_html(self, user: str, note_id: int) -> str:
        """Return an HTML preview of a note the user may read, with title, owner and body escaped.

        Each body line becomes its own <p>. Raises PermissionError like read().
        """
        note = self.read(user, note_id)
        paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in note.body.splitlines() if line.strip())
        return (
            f'<article class="note"><h1>{html.escape(note.title)}</h1>'
            f'<p class="by">by {html.escape(note.owner)}</p>{paragraphs}</article>'
        )
