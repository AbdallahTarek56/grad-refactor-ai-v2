"""The client address book, kept in SQLite."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    client_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT
)
"""
EDITABLE = frozenset({"name", "email", "phone"})


@dataclass(frozen=True)
class Client:
    """A company or person who books events."""

    client_id: int
    name: str
    email: str
    phone: str | None


class ClientBook:
    """Clients stored in an open SQLite connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.execute(SCHEMA)

    def add(self, name: str, email: str, phone: str | None = None) -> int:
        """Store a new client and return their id."""
        cursor = self.conn.execute(
            "INSERT INTO clients (name, email, phone) VALUES (?, ?, ?)",
            (name, email, phone),
        )
        if cursor.lastrowid is None:
            raise sqlite3.DatabaseError("insert did not return a row id")
        return cursor.lastrowid

    def get(self, client_id: int) -> Client | None:
        """The client with this id, or None."""
        row = self.conn.execute(
            "SELECT client_id, name, email, phone FROM clients WHERE client_id = ?",
            (client_id,),
        ).fetchone()
        return Client(*row) if row else None

    def find_by_name(self, name: str) -> list[Client]:
        """Clients whose name contains ``name``, sorted by name."""
        rows = self.conn.execute(
            "SELECT client_id, name, email, phone FROM clients "
            "WHERE name LIKE ? ORDER BY name",
            (f"%{name}%",),
        ).fetchall()
        return [Client(*row) for row in rows]

    def update(self, client_id: int, **fields: str | None) -> None:
        """Change some of a client's details (name, email or phone)."""
        unknown = set(fields) - EDITABLE
        if unknown:
            raise ValueError(f"cannot change {', '.join(sorted(unknown))}")
        if not fields:
            return
        columns = sorted(fields)
        assignments = ", ".join(f"{column} = ?" for column in columns)
        self.conn.execute(
            f"UPDATE clients SET {assignments} WHERE client_id = ?",
            [*(fields[column] for column in columns), client_id],
        )
