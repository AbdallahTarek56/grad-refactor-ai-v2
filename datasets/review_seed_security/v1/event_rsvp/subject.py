"""Event invitations with RSVP links, kept in sqlite.

Rules of the application:
- An organizer creates an event with a capacity and an RSVP deadline. Only the
  organizer may invite guests, change the capacity, cancel the event or see the
  attendee list.
- Each invitation gets a secret token (secrets.token_urlsafe(TOKEN_BYTES)). The RSVP
  link carries "<invitation id>.<token>". Only the SHA-256 of the token is stored and
  it is compared in constant time.
- A guest answers "yes", "no" or "maybe" until the deadline; answers can be changed.
  A "yes" is refused when the event is full. Guests may bring up to MAX_PLUS_ONES.
- Re-inviting a guest replaces their old token, so a leaked link stops working.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime

TOKEN_BYTES = 24
MAX_CAPACITY = 500
MAX_PLUS_ONES = 2
MAX_GUESTS = 1000
ANSWERS = ("yes", "no", "maybe")

SCHEMA = """
CREATE TABLE events (id INTEGER PRIMARY KEY, organizer TEXT, title TEXT, capacity INTEGER, deadline TEXT, cancelled INTEGER);
CREATE TABLE invitations (
    id INTEGER PRIMARY KEY, event_id INTEGER, email TEXT, token_hash TEXT, answer TEXT, plus_ones INTEGER,
    UNIQUE (event_id, email)
);
"""


@dataclass
class Event:
    id: int
    organizer: str
    title: str
    capacity: int
    deadline: datetime
    cancelled: bool


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class RsvpBook:
    """Events, invitations and answers of one community site."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def create_event(self, organizer: str, title: str, capacity: int, deadline: datetime) -> int:
        """Create an event and return its id; ValueError for an empty title or capacity outside 1..MAX_CAPACITY."""
        if not title.strip():
            raise ValueError("title is required")
        if not 1 <= capacity <= MAX_CAPACITY:
            raise ValueError(f"capacity must be between 1 and {MAX_CAPACITY}")
        cur = self.conn.execute(
            "INSERT INTO events (organizer, title, capacity, deadline, cancelled) VALUES (?, ?, ?, ?, 0)",
            (organizer, title, capacity, deadline.isoformat()),
        )
        return cur.lastrowid

    def get_event(self, event_id: int) -> Event:
        """Return the event; KeyError when it does not exist."""
        row = self.conn.execute(
            "SELECT id, organizer, title, capacity, deadline, cancelled FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        if row is None:
            raise KeyError(event_id)
        return Event(row[0], row[1], row[2], row[3], datetime.fromisoformat(row[4]), bool(row[5]))

    def _organized_by(self, event_id: int, user: str) -> Event:
        event = self.get_event(event_id)
        if event.organizer != user:
            raise PermissionError("only the organizer can manage this event")
        return event

    def invite(self, event_id: int, user: str, email: str) -> str:
        """Invite email (lower-cased) and return the RSVP link value "<id>.<token>".

        Only the organizer may invite (PermissionError). An email without "@" or a
        guest list already at MAX_GUESTS raises ValueError. Inviting the same email
        again issues a new token and resets the answer.
        """
        self._organized_by(event_id, user)
        email = email.strip().lower()
        if "@" not in email:
            raise ValueError("a guest email address is required")
        count = self.conn.execute("SELECT COUNT(*) FROM invitations WHERE event_id = ?", (event_id,)).fetchone()[0]
        token = secrets.token_urlsafe(TOKEN_BYTES)
        token_hash = _hash_token(token)
        row = self.conn.execute("SELECT id FROM invitations WHERE event_id = ? AND email = ?", (event_id, email)).fetchone()
        if row is not None:
            self.conn.execute("UPDATE invitations SET token_hash = ?, answer = NULL, plus_ones = 0 WHERE id = ?", (token_hash, row[0]))
            return f"{row[0]}.{token}"
        if count >= MAX_GUESTS:
            raise ValueError("guest list is full")
        cur = self.conn.execute(
            "INSERT INTO invitations (event_id, email, token_hash, answer, plus_ones) VALUES (?, ?, ?, NULL, 0)",
            (event_id, email, token_hash),
        )
        return f"{cur.lastrowid}.{token}"

    def _invitation(self, link: str) -> tuple[int, int]:
        invitation_id, _, token = link.partition(".")
        row = None
        if invitation_id.isdigit():
            row = self.conn.execute("SELECT id, event_id, token_hash FROM invitations WHERE id = ?", (int(invitation_id),)).fetchone()
        if row is None or not hmac.compare_digest(row[2], _hash_token(token)):
            raise PermissionError("this RSVP link is not valid")
        return row[0], row[1]

    def respond(self, link: str, answer: str, now: datetime, plus_ones: int = 0) -> None:
        """Record a guest's answer through their RSVP link.

        Raises PermissionError for an unknown or wrong link; ValueError for an answer
        outside ANSWERS, plus_ones outside 0..MAX_PLUS_ONES (only with "yes"), a
        cancelled event, a reply after the deadline or a "yes" that would exceed capacity.
        """
        if answer not in ANSWERS:
            raise ValueError(f"answer must be one of {ANSWERS}")
        if not 0 <= plus_ones <= MAX_PLUS_ONES or (plus_ones and answer != "yes"):
            raise ValueError(f"plus ones must be 0..{MAX_PLUS_ONES} and only with yes")
        invitation_id, event_id = self._invitation(link)
        event = self.get_event(event_id)
        if event.cancelled or now > event.deadline:
            raise ValueError("this event no longer takes replies")
        others = self.conn.execute(
            "SELECT COALESCE(SUM(1 + plus_ones), 0) FROM invitations WHERE event_id = ? AND answer = 'yes' AND id != ?",
            (event_id, invitation_id),
        ).fetchone()[0]
        if answer == "yes" and others + 1 + plus_ones > event.capacity:
            raise ValueError("sorry, the event is full")
        self.conn.execute("UPDATE invitations SET answer = ?, plus_ones = ? WHERE id = ?", (answer, plus_ones, invitation_id))

    def set_capacity(self, event_id: int, user: str, capacity: int) -> None:
        """Change the capacity (organizer only); ValueError outside 1..MAX_CAPACITY or below the seats already taken."""
        self._organized_by(event_id, user)
        if not 1 <= capacity <= MAX_CAPACITY:
            raise ValueError(f"capacity must be between 1 and {MAX_CAPACITY}")
        if capacity < self.seats_taken(event_id):
            raise ValueError("more guests already said yes")
        self.conn.execute("UPDATE events SET capacity = ? WHERE id = ?", (capacity, event_id))

    def cancel_event(self, event_id: int, user: str) -> None:
        """Cancel the event (organizer only, PermissionError otherwise)."""
        self._organized_by(event_id, user)
        self.conn.execute("UPDATE events SET cancelled = 1 WHERE id = ?", (event_id,))

    def seats_taken(self, event_id: int) -> int:
        """Return the guests saying yes plus their plus-ones (public, shown on the event page)."""
        row = self.conn.execute(
            "SELECT COALESCE(SUM(1 + plus_ones), 0) FROM invitations WHERE event_id = ? AND answer = 'yes'", (event_id,)
        ).fetchone()
        return row[0]

    def attendees(self, event_id: int, user: str) -> list[tuple[str, str, int]]:
        """Return (email, answer or "pending", plus_ones) for every guest, by email; organizer only."""
        self._organized_by(event_id, user)
        rows = self.conn.execute(
            "SELECT email, answer, plus_ones FROM invitations WHERE event_id = ? ORDER BY email", (event_id,)
        ).fetchall()
        return [(email, answer or "pending", plus) for email, answer, plus in rows]
