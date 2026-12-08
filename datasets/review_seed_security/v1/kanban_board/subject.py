"""Kanban boards for small teams: boards, members and cards stored in sqlite.

Rules of the application:
- A board has one owner. The owner adds and removes members; only the owner and members
  can see a board or touch its cards.
- Cards sit in one of COLUMNS and carry a colour label from ALLOWED_COLOURS.
- Titles are 1..MAX_TITLE characters, descriptions at most MAX_DESCRIPTION characters.
- A card may be deleted by its author or by the board owner.
- The board renders to HTML; every user-supplied value is HTML-escaped.
"""

from __future__ import annotations

import html
import sqlite3
from dataclasses import dataclass

MAX_TITLE = 120
MAX_DESCRIPTION = 2000
MAX_CARDS_PER_COLUMN = 50
COLUMNS = ("todo", "doing", "done")
ALLOWED_COLOURS = frozenset({"grey", "red", "amber", "green", "blue"})

SCHEMA = """
CREATE TABLE boards (id INTEGER PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL);
CREATE TABLE members (board_id INTEGER NOT NULL, user TEXT NOT NULL, PRIMARY KEY (board_id, user));
CREATE TABLE cards (
    id INTEGER PRIMARY KEY, board_id INTEGER NOT NULL, author TEXT NOT NULL, column_name TEXT NOT NULL,
    title TEXT NOT NULL, description TEXT NOT NULL, colour TEXT NOT NULL
);
"""


@dataclass
class Card:
    id: int
    board_id: int
    author: str
    column: str
    title: str
    description: str
    colour: str


class KanbanStore:
    """All boards of one workspace in a sqlite database."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def _owner_of(self, board_id: int) -> str:
        row = self.conn.execute("SELECT owner FROM boards WHERE id = ?", (board_id,)).fetchone()
        if row is None:
            raise KeyError(board_id)
        return row[0]

    def _require_member(self, board_id: int, user: str) -> None:
        owner = self._owner_of(board_id)
        row = self.conn.execute("SELECT 1 FROM members WHERE board_id = ? AND user = ?", (board_id, user)).fetchone()
        if user != owner and row is None:
            raise PermissionError("only board members can use this board")

    def _check_column(self, column: str) -> None:
        if column not in COLUMNS:
            raise ValueError(f"unknown column {column!r}")

    def create_board(self, owner: str, name: str) -> int:
        """Create a board owned by owner and return its id; an empty name raises ValueError."""
        if not name.strip():
            raise ValueError("board name is required")
        cur = self.conn.execute("INSERT INTO boards (name, owner) VALUES (?, ?)", (name, owner))
        return cur.lastrowid

    def add_member(self, board_id: int, by: str, user: str) -> None:
        """Add user to the board; only the owner may do this (PermissionError)."""
        if self._owner_of(board_id) != by:
            raise PermissionError("only the board owner can add members")
        self.conn.execute("INSERT OR IGNORE INTO members (board_id, user) VALUES (?, ?)", (board_id, user))

    def remove_member(self, board_id: int, by: str, user: str) -> None:
        """Remove user from the board; only the owner may do this (PermissionError)."""
        if self._owner_of(board_id) != by:
            raise PermissionError("only the board owner can remove members")
        self.conn.execute("DELETE FROM members WHERE board_id = ? AND user = ?", (board_id, user))

    def add_card(
        self, board_id: int, user: str, title: str, column: str = "todo", description: str = "", colour: str = "grey"
    ) -> Card:
        """Add a card and return it.

        Raises ValueError for an empty or too long title, a too long description, an
        unknown column, a colour outside ALLOWED_COLOURS or a full column, and
        PermissionError when user is not on the board.
        """
        if not title.strip() or len(title) > MAX_TITLE:
            raise ValueError(f"title must be 1 to {MAX_TITLE} characters")
        if len(description) > MAX_DESCRIPTION:
            raise ValueError("description is too long")
        if colour not in ALLOWED_COLOURS:
            raise ValueError(f"colour {colour!r} is not allowed")
        self._check_column(column)
        self._require_member(board_id, user)
        if len(self.cards(board_id, user, column)) >= MAX_CARDS_PER_COLUMN:
            raise ValueError(f"column {column} is full")
        cur = self.conn.execute(
            "INSERT INTO cards (board_id, author, column_name, title, description, colour) VALUES (?, ?, ?, ?, ?, ?)",
            (board_id, user, column, title, description, colour),
        )
        return Card(cur.lastrowid, board_id, user, column, title, description, colour)

    def get_card(self, card_id: int, user: str) -> Card:
        """Return a card; KeyError when it does not exist, PermissionError when user is not on its board."""
        row = self.conn.execute(
            "SELECT id, board_id, author, column_name, title, description, colour FROM cards WHERE id = ?", (card_id,)
        ).fetchone()
        if row is None:
            raise KeyError(card_id)
        self._require_member(row[1], user)
        return Card(*row)

    def move_card(self, card_id: int, user: str, column: str) -> None:
        """Move a card to another column; same errors as get_card plus ValueError for an unknown column."""
        self._check_column(column)
        card = self.get_card(card_id, user)
        self.conn.execute("UPDATE cards SET column_name = ? WHERE id = ?", (column, card.id))

    def delete_card(self, card_id: int, user: str) -> None:
        """Delete a card; only its author or the board owner may (PermissionError)."""
        card = self.get_card(card_id, user)
        if user != card.author and user != self._owner_of(card.board_id):
            raise PermissionError("only the author or the board owner can delete a card")
        self.conn.execute("DELETE FROM cards WHERE id = ?", (card.id,))

    def cards(self, board_id: int, user: str, column: str | None = None) -> list[Card]:
        """Return the board's cards in creation order, optionally only one column."""
        self._require_member(board_id, user)
        rows = self.conn.execute(
            "SELECT id, board_id, author, column_name, title, description, colour FROM cards WHERE board_id = ? ORDER BY id",
            (board_id,),
        ).fetchall()
        return [Card(*row) for row in rows if column is None or row[3] == column]

    def search(self, board_id: int, user: str, text: str) -> list[Card]:
        """Return the board's cards whose title contains text (case-insensitive)."""
        needle = text.lower()
        return [card for card in self.cards(board_id, user) if needle in card.title.lower()]

    def render_board(self, board_id: int, user: str) -> str:
        """Return the board as HTML: one <section> per column, one <li> per card, values escaped."""
        cards = self.cards(board_id, user)
        name = self.conn.execute("SELECT name FROM boards WHERE id = ?", (board_id,)).fetchone()[0]
        parts = [f"<h1>{html.escape(name)}</h1>"]
        for column in COLUMNS:
            items = "".join(_render_card(card) for card in cards if card.column == column)
            parts.append(f'<section class="column-{column}"><h2>{column}</h2><ul>{items}</ul></section>')
        return "\n".join(parts)


def _render_card(card: Card) -> str:
    title = html.escape(card.title)
    description = html.escape(card.description)
    author = html.escape(card.author)
    return f'<li class="card card-{card.colour}" title="{author}"><strong>{title}</strong><p>{description}</p></li>'
