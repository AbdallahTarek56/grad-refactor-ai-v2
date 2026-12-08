"""Website contact form: checking, storing and forwarding visitor messages.

Rules of the application:
- The form page embeds a CSRF token "<issued unix time>.<hmac>" bound to the visitor's
  session. A submission needs a token for the same session that is at most TOKEN_TTL
  old; the signature is compared in constant time.
- Fields: name (1..MAX_NAME), email (a plausible address up to MAX_EMAIL), subject
  (up to MAX_SUBJECT) and message (1..MAX_MESSAGE). Surrounding spaces are stripped.
- One email address may send at most MAX_PER_WINDOW messages per RATE_WINDOW.
- Submissions are kept in sqlite. Staff get an HTML notification in which every
  visitor value is HTML-escaped.
- After submitting, the visitor goes to the "next" address from the form only when it
  is a relative path or a URL on one of ALLOWED_REDIRECT_HOSTS; otherwise to
  DEFAULT_REDIRECT.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

MAX_NAME = 100
MAX_EMAIL = 254
MAX_SUBJECT = 150
MAX_MESSAGE = 5000
MAX_PER_WINDOW = 3
RATE_WINDOW = timedelta(hours=1)
TOKEN_TTL = timedelta(hours=2)
DEFAULT_REDIRECT = "/contact/thanks"
ALLOWED_REDIRECT_HOSTS = frozenset({"shop.example", "www.shop.example"})
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def safe_redirect(target: str) -> str:
    """Return target when it is a same-site path or an http(s) URL on an allowed host,
    otherwise DEFAULT_REDIRECT. Backslashes and other schemes are never followed."""
    if not target or "\\" in target:
        return DEFAULT_REDIRECT
    parts = urlsplit(target)
    if parts.scheme not in ("", "http", "https"):
        return DEFAULT_REDIRECT
    if parts.netloc and parts.netloc.lower() not in ALLOWED_REDIRECT_HOSTS:
        return DEFAULT_REDIRECT
    if not parts.netloc and not target.startswith("/"):
        return DEFAULT_REDIRECT
    return target


def _field(form: dict[str, str], name: str, limit: int, required: bool = True) -> str:
    value = str(form.get(name, "")).strip()
    if required and not value:
        raise ValueError(f"{name} is required")
    if len(value) > limit:
        raise ValueError(f"{name} is longer than {limit} characters")
    return value


@dataclass
class Submission:
    id: int
    name: str
    email: str
    subject: str
    message: str
    created_at: datetime


class ContactInbox:
    """Contact form submissions of one website."""

    def __init__(self, secret: bytes, path: str = ":memory:") -> None:
        if len(secret) < 16:
            raise ValueError("secret must be at least 16 bytes")
        self.secret = secret
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE submissions (id INTEGER PRIMARY KEY, name TEXT, email TEXT, subject TEXT, message TEXT, created_at TEXT)"
        )

    def _signature(self, session_id: str, issued: int) -> str:
        message = f"{session_id}|{issued}".encode("utf-8")
        return hmac.new(self.secret, message, hashlib.sha256).hexdigest()

    def form_token(self, session_id: str, now: datetime) -> str:
        """Return the CSRF token to embed in the form for this session; empty session: ValueError."""
        if not session_id:
            raise ValueError("session id is required")
        issued = int(now.timestamp())
        return f"{issued}.{self._signature(session_id, issued)}"

    def check_token(self, session_id: str, token: str, now: datetime) -> bool:
        """Return True when token was issued for session_id at most TOKEN_TTL before now."""
        issued_text, _, signature = token.partition(".")
        if not issued_text.isdigit() or not signature.isascii():
            return False
        issued = int(issued_text)
        if now.timestamp() - issued > TOKEN_TTL.total_seconds():
            return False
        return hmac.compare_digest(self._signature(session_id, issued), signature)

    def submit(self, form: dict[str, str], session_id: str, now: datetime) -> tuple[int, str]:
        """Store a submission and return (its id, the address to redirect to).

        Raises PermissionError for a missing, foreign or expired CSRF token (form
        field "token"), ValueError for a missing or too long field, an implausible
        email, or more than MAX_PER_WINDOW messages from one email per RATE_WINDOW.
        """
        if not self.check_token(session_id, str(form.get("token", "")), now):
            raise PermissionError("the form has expired, please reload the page")
        name = _field(form, "name", MAX_NAME)
        email = _field(form, "email", MAX_EMAIL).lower()
        subject = _field(form, "subject", MAX_SUBJECT, required=False)
        message = _field(form, "message", MAX_MESSAGE)
        if not EMAIL.match(email):
            raise ValueError("email address looks wrong")
        since = (now - RATE_WINDOW).isoformat()
        recent = self.conn.execute("SELECT COUNT(*) FROM submissions WHERE email = ? AND created_at > ?", (email, since)).fetchone()[0]
        if recent >= MAX_PER_WINDOW:
            raise ValueError("too many messages, please try again later")
        cur = self.conn.execute(
            "INSERT INTO submissions (name, email, subject, message, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, email, subject, message, now.isoformat()),
        )
        return cur.lastrowid, safe_redirect(str(form.get("next", "")))

    def get(self, submission_id: int) -> Submission:
        """Return one submission; KeyError when there is none with that id."""
        row = self.conn.execute(
            "SELECT id, name, email, subject, message, created_at FROM submissions WHERE id = ?", (submission_id,)
        ).fetchone()
        if row is None:
            raise KeyError(submission_id)
        return _to_submission(row)

    def by_email(self, email: str) -> list[Submission]:
        """Return all submissions from an email address (case-insensitive), oldest first."""
        rows = self.conn.execute(
            "SELECT id, name, email, subject, message, created_at FROM submissions WHERE email = ? ORDER BY id",
            (email.strip().lower(),),
        ).fetchall()
        return [_to_submission(row) for row in rows]

    def notification_html(self, submission_id: int) -> str:
        """Return the staff notification e-mail body for a submission, every value escaped."""
        sub = self.get(submission_id)
        subject = html.escape(sub.subject or "(no subject)")
        body = html.escape(sub.message).replace("\n", "<br>")
        return (
            f"<h2>{subject}</h2>"
            f'<p>From {html.escape(sub.name)} &lt;<a href="mailto:{html.escape(sub.email)}">{html.escape(sub.email)}</a>&gt;</p>'
            f"<p>{body}</p>"
        )


def _to_submission(row: tuple) -> Submission:
    return Submission(row[0], row[1], row[2], row[3], row[4], datetime.fromisoformat(row[5]))
