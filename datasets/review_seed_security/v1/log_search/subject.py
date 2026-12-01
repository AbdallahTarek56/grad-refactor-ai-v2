"""Application log search: store log records in SQLite, search them and show results as HTML.

Every record has a time, a level from ALLOWED_LEVELS, a source (service name) and a message.
Search terms are matched as plain substrings: the LIKE wildcards % and _ in a term are
escaped, so "50%" finds "50%" and not "500". A search returns at most MAX_RESULTS records,
newest first. Records from the "audit" source hold security events: only users with the
"auditor" or "admin" role may search them or see them in results. Purging old records is
for admins only. Result pages escape every logged value.
"""

from __future__ import annotations

import html
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

ALLOWED_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
AUDIT_SOURCE = "audit"
AUDIT_ROLES = frozenset({"auditor", "admin"})
ADMIN_ROLES = frozenset({"admin"})
MAX_RESULTS = 200
MAX_TERM = 100
MAX_MESSAGE = 4000
MIN_RETENTION = timedelta(days=30)


@dataclass(frozen=True)
class LogRecord:
    id: int
    logged_at: datetime
    level: str
    source: str
    message: str


def escape_like(term: str) -> str:
    """Return term with \\, % and _ escaped for a LIKE pattern that uses ESCAPE '\\'."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _check_level(level: str) -> str:
    level = level.upper()
    if level not in ALLOWED_LEVELS:
        raise ValueError(f"unknown log level {level!r}")
    return level


def _record(row: tuple) -> LogRecord:
    return LogRecord(row[0], datetime.fromisoformat(row[1]), row[2], row[3], row[4])


class LogStore:
    """Log records in SQLite."""

    def __init__(self, db: str = ":memory:") -> None:
        self.conn = sqlite3.connect(db)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY, logged_at TEXT, level TEXT, source TEXT, message TEXT)"
        )

    def _require_role(self, role: str, allowed: frozenset[str]) -> None:
        if role not in allowed:
            raise PermissionError(f"role {role!r} may not do this")

    def append(self, logged_at: datetime, level: str, source: str, message: str) -> int:
        """Store one record and return its id.

        A level outside ALLOWED_LEVELS (any case), an empty source or a message longer than
        MAX_MESSAGE raises ValueError.
        """
        level = _check_level(level)
        if not source:
            raise ValueError("source is required")
        if len(message) > MAX_MESSAGE:
            raise ValueError(f"message is longer than {MAX_MESSAGE} characters")
        stamp = logged_at.isoformat()
        cursor = self.conn.execute(
            "INSERT INTO logs (logged_at, level, source, message) VALUES (?, ?, ?, ?)", (stamp, level, source, message)
        )
        return int(cursor.lastrowid)

    def search(self, role: str, term: str, level: str | None = None, source: str | None = None) -> list[LogRecord]:
        """Return records whose message contains term (case-insensitive for ASCII), newest first.

        Optional level and source narrow the search. Searching the audit source without an
        AUDIT_ROLES role raises PermissionError; other searches leave audit records out for
        such users. A term longer than MAX_TERM or an unknown level raises ValueError.
        """
        if len(term) > MAX_TERM:
            raise ValueError(f"search term is longer than {MAX_TERM} characters")
        if source == AUDIT_SOURCE and role not in AUDIT_ROLES:
            raise PermissionError("only auditors can search the audit log")
        pattern = f"%{escape_like(term)}%"
        rows = self.conn.execute(
            "SELECT id, logged_at, level, source, message FROM logs WHERE message LIKE ? ESCAPE '\\' ORDER BY logged_at DESC, id DESC",
            (pattern,),
        )
        wanted = _check_level(level) if level else None
        found = []
        for record in map(_record, rows):
            if record.source == AUDIT_SOURCE and role not in AUDIT_ROLES:
                continue
            if (wanted and record.level != wanted) or (source and record.source != source):
                continue
            found.append(record)
        return found[:MAX_RESULTS]

    def get(self, role: str, record_id: int) -> LogRecord:
        """Return one record; KeyError if unknown, PermissionError for audit records without an audit role."""
        row = self.conn.execute(
            "SELECT id, logged_at, level, source, message FROM logs WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"no log record {record_id}")
        record = _record(row)
        if record.source == AUDIT_SOURCE and role not in AUDIT_ROLES:
            raise PermissionError("only auditors can read audit records")
        return record

    def count_by_level(self, source: str, since: datetime) -> dict[str, int]:
        """Return {level: count} for one source since a time, every allowed level present (0 when none)."""
        start = since.isoformat()
        rows = self.conn.execute(
            "SELECT level, COUNT(*) FROM logs WHERE source = ? AND logged_at >= ? GROUP BY level", (source, start)
        )
        counts = dict.fromkeys(ALLOWED_LEVELS, 0)
        counts.update(dict(rows.fetchall()))
        return counts

    def purge(self, role: str, before: datetime, now: datetime) -> int:
        """Delete non-audit records older than before and return how many went; admins only.

        Purging records younger than MIN_RETENTION (before > now - MIN_RETENTION) raises ValueError.
        """
        self._require_role(role, ADMIN_ROLES)
        if before > now - MIN_RETENTION:
            raise ValueError("records must be kept for at least 30 days")
        cutoff = before.isoformat()
        cursor = self.conn.execute(
            "DELETE FROM logs WHERE logged_at < ? AND source != ?", (cutoff, AUDIT_SOURCE)
        )
        return cursor.rowcount

    def render_results(self, records: list[LogRecord], term: str) -> str:
        """Return an HTML table of records with a heading naming the term; every value is escaped."""
        rows = "".join(
            f'<tr class="{html.escape(r.level.lower())}"><td>{r.logged_at:%Y-%m-%d %H:%M:%S}</td>'
            f"<td>{html.escape(r.level)}</td>"
            f"<td>{html.escape(r.source)}</td><td>{html.escape(r.message)}</td></tr>"
            for r in records
        )
        heading = f"<h2>{len(records)} results for &quot;{html.escape(term)}&quot;</h2>"
        return f"{heading}<table>{rows}</table>"
