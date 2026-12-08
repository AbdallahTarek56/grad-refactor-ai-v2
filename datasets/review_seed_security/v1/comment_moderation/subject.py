"""Article comments with reporting and moderation, stored in sqlite.

Anyone can post a comment of 1..MAX_BODY characters under a name of
1..MAX_AUTHOR characters. The author may edit a comment within EDIT_WINDOW
of posting it. Readers report comments with a reason from ALLOWED_REASONS;
a comment with HIDE_AFTER_REPORTS reports is hidden automatically.
Moderators hide, restore and delete any comment; authors may delete their
own. Comments are rendered as HTML with every user value escaped and line
breaks turned into <br>.
"""

from __future__ import annotations

import html
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

MAX_BODY = 2000
MAX_AUTHOR = 40
EDIT_WINDOW = timedelta(minutes=10)
HIDE_AFTER_REPORTS = 3
ALLOWED_REASONS = ("spam", "abuse", "off-topic")


@dataclass
class Comment:
    id: int
    article: str
    author: str
    body: str
    posted: datetime
    hidden: bool


def _check_body(body: str) -> str:
    body = body.strip()
    if not body:
        raise ValueError("comment is empty")
    if len(body) > MAX_BODY:
        raise ValueError(f"comment is longer than {MAX_BODY} characters")
    return body


def render_comment(comment: Comment) -> str:
    """Return one comment as an HTML <article>, escaping the author and body."""
    lines = [html.escape(line) for line in comment.body.split("\n")]
    return (
        f'<article id="c{comment.id}"><h4>{html.escape(comment.author)}</h4>'
        f"<p>{'<br>'.join(lines)}</p></article>"
    )


class CommentBoard:
    """Comments on all articles of one site."""

    def __init__(self, moderators: set[str], path: str = ":memory:") -> None:
        self.moderators = set(moderators)
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE comments (id INTEGER PRIMARY KEY, article TEXT NOT NULL, author TEXT NOT NULL, "
            "body TEXT NOT NULL, posted TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0)"
        )
        self.conn.execute("CREATE TABLE reports (comment_id INTEGER, reporter TEXT, reason TEXT, PRIMARY KEY (comment_id, reporter))")

    def _require_moderator(self, actor: str) -> None:
        if actor not in self.moderators:
            raise PermissionError("only moderators can do this")

    def _set_hidden(self, comment_id: int, hidden: bool) -> None:
        self.conn.execute("UPDATE comments SET hidden = ? WHERE id = ?", (int(hidden), comment_id))
        self.conn.commit()

    def get(self, comment_id: int) -> Comment:
        """Return the comment with this id; KeyError if there is none."""
        row = self.conn.execute("SELECT id, article, author, body, posted, hidden FROM comments WHERE id = ?", (comment_id,)).fetchone()
        if row is None:
            raise KeyError(comment_id)
        return Comment(row[0], row[1], row[2], row[3], datetime.fromisoformat(row[4]), bool(row[5]))

    def post(self, article: str, author: str, body: str, now: datetime) -> int:
        """Store a new visible comment and return its id.

        Raises ValueError for an empty or too long author or body.
        """
        if not author.strip() or len(author) > MAX_AUTHOR:
            raise ValueError("author name is empty or too long")
        body = _check_body(body)
        cursor = self.conn.execute(
            "INSERT INTO comments (article, author, body, posted) VALUES (?, ?, ?, ?)",
            (article, author, body, now.isoformat()),
        )
        self.conn.commit()
        return cursor.lastrowid

    def edit(self, actor: str, comment_id: int, body: str, now: datetime) -> None:
        """Replace the body of actor's own comment.

        Raises PermissionError when actor is not the author or EDIT_WINDOW
        has passed, ValueError for a bad body and KeyError for an unknown id.
        """
        comment = self.get(comment_id)
        if comment.author != actor:
            raise PermissionError("only the author can edit a comment")
        if now - comment.posted > EDIT_WINDOW:
            raise PermissionError("the edit window has closed")
        body = _check_body(body)
        self.conn.execute("UPDATE comments SET body = ? WHERE id = ?", (body, comment.id))
        self.conn.commit()

    def report(self, reporter: str, comment_id: int, reason: str) -> int:
        """Record a report and return the comment's report count.

        Raises ValueError for a reason outside ALLOWED_REASONS. A reader's
        second report of the same comment is not counted again. Reaching
        HIDE_AFTER_REPORTS hides the comment.
        """
        if reason not in ALLOWED_REASONS:
            raise ValueError(f"unknown report reason {reason!r}")
        comment = self.get(comment_id)
        self.conn.execute("INSERT OR IGNORE INTO reports (comment_id, reporter, reason) VALUES (?, ?, ?)", (comment.id, reporter, reason))
        count = self.conn.execute("SELECT COUNT(*) FROM reports WHERE comment_id = ?", (comment.id,)).fetchone()[0]
        if count >= HIDE_AFTER_REPORTS:
            self._set_hidden(comment.id, True)
        self.conn.commit()
        return count

    def hide(self, actor: str, comment_id: int) -> None:
        """Hide a comment (moderators only, PermissionError otherwise)."""
        self._require_moderator(actor)
        self._set_hidden(self.get(comment_id).id, True)

    def restore(self, actor: str, comment_id: int) -> None:
        """Show a hidden comment again and clear its reports (moderators only)."""
        self._require_moderator(actor)
        comment = self.get(comment_id)
        self.conn.execute("DELETE FROM reports WHERE comment_id = ?", (comment.id,))
        self._set_hidden(comment.id, False)

    def delete(self, actor: str, comment_id: int) -> None:
        """Delete a comment and its reports.

        Only its author or a moderator may (PermissionError otherwise).
        """
        comment = self.get(comment_id)
        if actor != comment.author and actor not in self.moderators:
            raise PermissionError("only the author or a moderator can delete a comment")
        self.conn.execute("DELETE FROM reports WHERE comment_id = ?", (comment.id,))
        self.conn.execute("DELETE FROM comments WHERE id = ?", (comment.id,))
        self.conn.commit()

    def visible(self, article: str) -> list[Comment]:
        """Return the article's visible comments, oldest first."""
        rows = self.conn.execute("SELECT id FROM comments WHERE article = ? AND hidden = 0 ORDER BY posted, id", (article,)).fetchall()
        return [self.get(row[0]) for row in rows]

    def queue(self, actor: str) -> list[Comment]:
        """Return hidden comments for review, oldest first (moderators only)."""
        self._require_moderator(actor)
        rows = self.conn.execute("SELECT id FROM comments WHERE hidden = 1 ORDER BY posted, id").fetchall()
        return [self.get(row[0]) for row in rows]

    def render_article(self, article: str) -> str:
        """Return the visible comments of the article as an HTML section."""
        parts = [render_comment(comment) for comment in self.visible(article)]
        count = len(parts)
        return f'<section class="comments" data-count="{count}">' + "".join(parts) + "</section>"
