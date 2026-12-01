"""Audit trail: append-only records of who did what, kept in sqlite.

Every record stores an HMAC-SHA256 over its own fields and the previous
record's MAC, so a row edited or deleted directly in the database breaks
verify_chain(). Viewing is limited by role: auditors and admins see every
record, a manager sees the records of the people in their team, anyone else
only their own. Only auditors may export records as JSON, and an export can be
loaded into an empty trail after every MAC in it has been checked.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime

FULL_ACCESS_ROLES = ("auditor", "admin")
MIN_KEY_BYTES = 32
MAX_DETAIL = 500
MAX_FIELD = 80
PAGE_SIZE = 50
MAX_EXPORT_RECORDS = 10_000
GENESIS_MAC = "0" * 64

SCHEMA = """
CREATE TABLE records (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    target TEXT NOT NULL, detail TEXT NOT NULL, mac TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Record:
    id: int
    at: str
    actor: str
    action: str
    target: str
    detail: str
    mac: str


@dataclass(frozen=True)
class Viewer:
    name: str
    role: str
    team: frozenset[str] = frozenset()


class AuditTrail:
    """One chained audit log in a sqlite database."""

    def __init__(self, key: bytes, path: str = ":memory:") -> None:
        if len(key) < MIN_KEY_BYTES:
            raise ValueError("audit key must be at least 32 bytes")
        self.key = key
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def _mac(self, prev: str, at: str, actor: str, action: str, target: str, detail: str) -> str:
        message = json.dumps([prev, at, actor, action, target, detail]).encode("utf-8")
        return hmac.new(self.key, message, hashlib.sha256).hexdigest()

    def _all(self) -> list[Record]:
        rows = self.conn.execute("SELECT id, at, actor, action, target, detail, mac FROM records ORDER BY id")
        return [Record(*row) for row in rows]

    def _insert(self, at: str, actor: str, action: str, target: str, detail: str, mac: str) -> int:
        cursor = self.conn.execute(
            "INSERT INTO records (at, actor, action, target, detail, mac) VALUES (?, ?, ?, ?, ?, ?)",
            (at, actor, action, target, detail, mac),
        )
        return cursor.lastrowid

    def _require_can_see(self, viewer: Viewer, actor: str) -> None:
        if viewer.role in FULL_ACCESS_ROLES or viewer.name == actor:
            return
        if viewer.role != "manager" or actor not in viewer.team:
            raise PermissionError(f"{viewer.name} may not see the records of {actor}")

    def record(self, actor: str, action: str, target: str, at: datetime, detail: str = "") -> int:
        """Append a record and return its id.

        Raises ValueError for an empty actor or action, a field over MAX_FIELD
        characters or a detail over MAX_DETAIL characters.
        """
        if not actor or not action:
            raise ValueError("actor and action are required")
        if max(len(actor), len(action), len(target)) > MAX_FIELD:
            raise ValueError("actor, action or target is too long")
        if len(detail) > MAX_DETAIL:
            raise ValueError("detail is too long")
        row = self.conn.execute("SELECT mac FROM records ORDER BY id DESC LIMIT 1").fetchone()
        stamp = at.isoformat()
        mac = self._mac(row[0] if row else GENESIS_MAC, stamp, actor, action, target, detail)
        return self._insert(stamp, actor, action, target, detail, mac)

    def history_of(self, viewer: Viewer, actor: str, page: int = 0) -> list[Record]:
        """Return one page (PAGE_SIZE records, oldest first) of what actor did.

        Raises PermissionError unless viewer is that actor, has a full-access
        role, or is a manager with actor in their team; ValueError for page < 0.
        """
        if page < 0:
            raise ValueError("page must be 0 or more")
        self._require_can_see(viewer, actor)
        offset = page * PAGE_SIZE
        rows = self.conn.execute("SELECT id, at, actor, action, target, detail, mac FROM records WHERE actor = ? ORDER BY id LIMIT ? OFFSET ?", (actor, PAGE_SIZE, offset))
        return [Record(*row) for row in rows]

    def count_for(self, viewer: Viewer, actor: str) -> int:
        """Return how many records actor has; same permission rule as history_of()."""
        self._require_can_see(viewer, actor)
        return self.conn.execute("SELECT COUNT(*) FROM records WHERE actor = ?", (actor,)).fetchone()[0]

    def on_target(self, viewer: Viewer, target: str) -> list[Record]:
        """Return every record about one target, oldest first; full-access roles only."""
        if viewer.role not in FULL_ACCESS_ROLES:
            raise PermissionError("only auditors and admins can search by target")
        rows = self.conn.execute("SELECT id, at, actor, action, target, detail, mac FROM records WHERE target = ? ORDER BY id", (target,))
        return [Record(*row) for row in rows]

    def verify_chain(self) -> int | None:
        """Return the id of the first record whose MAC does not match, or None when the chain is intact."""
        prev = GENESIS_MAC
        for rec in self._all():
            expected = self._mac(prev, rec.at, rec.actor, rec.action, rec.target, rec.detail)
            if not hmac.compare_digest(expected, rec.mac):
                return rec.id
            prev = rec.mac
        return None

    def export_json(self, viewer: Viewer) -> str:
        """Return all records as a JSON list of objects; auditors only (PermissionError).

        Raises ValueError when the trail holds more than MAX_EXPORT_RECORDS records.
        """
        if viewer.role != "auditor":
            raise PermissionError("only auditors can export the audit trail")
        records = self._all()
        if len(records) > MAX_EXPORT_RECORDS:
            raise ValueError("too many records to export at once")
        return json.dumps([asdict(rec) for rec in records])

    def import_json(self, text: str) -> int:
        """Load an export into this empty trail and return the number of records.

        Raises ValueError when the trail is not empty, the text is not a JSON
        list of records, or any MAC in the chain does not match (nothing is loaded).
        """
        if self._all():
            raise ValueError("can only import into an empty trail")
        try:
            items = [Record(**item) for item in json.loads(text)]
        except (json.JSONDecodeError, TypeError) as error:
            raise ValueError(f"not an audit export: {error}") from None
        prev = GENESIS_MAC
        for rec in items:
            expected = self._mac(prev, rec.at, rec.actor, rec.action, rec.target, rec.detail)
            if not hmac.compare_digest(expected, str(rec.mac)):
                raise ValueError(f"record {rec.id} was altered")
            prev = rec.mac
        for rec in items:
            self._insert(rec.at, rec.actor, rec.action, rec.target, rec.detail, rec.mac)
        return len(items)
