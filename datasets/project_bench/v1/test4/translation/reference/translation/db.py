"""SQLite storage for the client book."""

from __future__ import annotations

import sqlite3

from translation.clients import Client

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    client_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    payment_terms_days INTEGER NOT NULL,
    discount_percent INTEGER NOT NULL,
    vat_exempt INTEGER NOT NULL
)
"""

# Sort keys offered in the client list screen, mapped to their column.
SORT_COLUMNS = {
    "name": "name",
    "terms": "payment_terms_days",
    "discount": "discount_percent",
}


def _to_client(row: tuple) -> Client:
    client_id, name, email, terms, discount, exempt = row
    return Client(client_id, name, email, terms, discount, bool(exempt))


class ClientStore:
    """Clients kept in an SQLite database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.execute(SCHEMA)

    def save(self, client: Client) -> None:
        """Insert a client or replace the stored one with the same id."""
        self.conn.execute(
            "INSERT OR REPLACE INTO clients VALUES (?, ?, ?, ?, ?, ?)",
            (
                client.client_id,
                client.name,
                client.email,
                client.payment_terms_days,
                client.discount_percent,
                int(client.vat_exempt),
            ),
        )
        self.conn.commit()

    def get(self, client_id: str) -> Client | None:
        """Return a client by id, or None when it is unknown."""
        row = self.conn.execute(
            "SELECT client_id, name, email, payment_terms_days, discount_percent, vat_exempt"
            " FROM clients WHERE client_id = ?",
            (client_id,),
        ).fetchone()
        return _to_client(row) if row else None

    def search(self, text: str) -> list[Client]:
        """Clients whose name contains text, ignoring case, ordered by name."""
        rows = self.conn.execute(
            "SELECT client_id, name, email, payment_terms_days, discount_percent, vat_exempt"
            " FROM clients WHERE lower(name) LIKE ? ORDER BY name",
            (f"%{text.lower()}%",),
        ).fetchall()
        return [_to_client(row) for row in rows]

    def list_all(self, sort: str = "name") -> list[Client]:
        """Every client, ordered by one of the SORT_COLUMNS keys, then by id."""
        if sort not in SORT_COLUMNS:
            raise ValueError(f"cannot sort clients by {sort!r}")
        column = SORT_COLUMNS[sort]
        rows = self.conn.execute(
            "SELECT client_id, name, email, payment_terms_days, discount_percent, vat_exempt"
            f" FROM clients ORDER BY {column}, client_id"
        ).fetchall()
        return [_to_client(row) for row in rows]
