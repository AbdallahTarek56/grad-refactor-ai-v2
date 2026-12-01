"""Email address verification with short numeric codes.

Starting verification for an address creates a CODE_DIGITS-digit code that
is valid for CODE_TTL. Only a SHA-256 hash of the code is kept. A new code
can be requested once RESEND_COOLDOWN has passed since the last one, and it
replaces the old code. After MAX_ATTEMPTS wrong guesses the pending code is
locked until a new one is requested. After a successful check the user is
sent to a "next" URL, but only to a relative path or an https URL on one of
ALLOWED_REDIRECT_HOSTS; anything else goes to DEFAULT_REDIRECT.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

CODE_DIGITS = 6
CODE_SPACE = 10**CODE_DIGITS
CODE_TTL = timedelta(minutes=15)
RESEND_COOLDOWN = timedelta(seconds=60)
MAX_ATTEMPTS = 5
MAX_EMAIL_LENGTH = 254
MAX_NEXT_LENGTH = 512
DEFAULT_REDIRECT = "/account"
ALLOWED_REDIRECT_HOSTS = frozenset({"example.com", "app.example.com"})
ALLOWED_REDIRECT_SCHEMES = ("", "https")


@dataclass
class PendingCode:
    code_hash: str
    sent_at: datetime
    attempts: int = 0


def normalize_email(email: str) -> str:
    """Return the address trimmed and lower-cased.

    Raises ValueError when it is longer than MAX_EMAIL_LENGTH or does not
    have exactly one "@" with text on both sides and a dot in the domain.
    """
    email = email.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH:
        raise ValueError("email address is too long")
    local, at, domain = email.partition("@")
    if not at or not local or "@" in domain or "." not in domain.strip("."):
        raise ValueError(f"not an email address: {email!r}")
    return email


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def safe_redirect(next_url: str) -> str:
    """Return next_url when it is safe to redirect to, otherwise DEFAULT_REDIRECT.

    Safe means a relative path starting with a single "/" or an https URL
    whose host is in ALLOWED_REDIRECT_HOSTS. Backslashes, control characters
    and over-long values are never safe.
    """
    if not next_url or len(next_url) > MAX_NEXT_LENGTH:
        return DEFAULT_REDIRECT
    if "\\" in next_url or any(ord(char) < 32 for char in next_url):
        return DEFAULT_REDIRECT
    parts = urlsplit(next_url)
    if parts.scheme not in ALLOWED_REDIRECT_SCHEMES:
        return DEFAULT_REDIRECT
    if parts.netloc and parts.netloc not in ALLOWED_REDIRECT_HOSTS:
        return DEFAULT_REDIRECT
    if not parts.netloc and (parts.scheme or not next_url.startswith("/")):
        return DEFAULT_REDIRECT
    return next_url


def render_email(name: str, code: str, minutes: int) -> str:
    """Return the HTML body of the verification email, with name escaped."""
    return (
        f"<p>Hello {html.escape(name)},</p>"
        f"<p>Your verification code is <strong>{html.escape(code)}</strong>.</p>"
        f"<p>It expires in {minutes} minutes.</p>"
    )


class EmailVerifier:
    """Pending codes and verified addresses of one application."""

    def __init__(self) -> None:
        self.pending: dict[str, PendingCode] = {}
        self.verified: set[str] = set()

    def start(self, email: str, now: datetime) -> str:
        """Create a new code for email at now and return it (to be mailed).

        Raises ValueError for a malformed address or one that is already
        verified, and PermissionError when the previous code was sent less
        than RESEND_COOLDOWN ago.
        """
        email = normalize_email(email)
        if email in self.verified:
            raise ValueError("address is already verified")
        previous = self.pending.get(email)
        if previous is not None and now - previous.sent_at < RESEND_COOLDOWN:
            raise PermissionError("wait before requesting another code")
        code = f"{secrets.randbelow(CODE_SPACE):0{CODE_DIGITS}d}"
        self.pending[email] = PendingCode(_hash_code(code), now)
        return code

    def check(self, email: str, code: str, now: datetime) -> bool:
        """Return True and mark email verified when code is its current code.

        A wrong code counts an attempt and returns False. Raises KeyError
        when no code is pending, ValueError when it has expired (it is then
        dropped) and PermissionError after MAX_ATTEMPTS wrong attempts.
        """
        email = normalize_email(email)
        pending = self.pending[email]
        if now - pending.sent_at >= CODE_TTL:
            del self.pending[email]
            raise ValueError("code has expired")
        if pending.attempts >= MAX_ATTEMPTS:
            raise PermissionError("too many wrong codes, request a new one")
        code = code.strip()
        if len(code) != CODE_DIGITS or not code.isdigit() or not code.isascii():
            pending.attempts += 1
            return False
        if not hmac.compare_digest(pending.code_hash, _hash_code(code)):
            pending.attempts += 1
            return False
        del self.pending[email]
        self.verified.add(email)
        return True

    def attempts_left(self, email: str) -> int:
        """Return how many guesses remain for the pending code (KeyError if none)."""
        return max(0, MAX_ATTEMPTS - self.pending[normalize_email(email)].attempts)

    def complete(self, email: str, code: str, next_url: str, now: datetime) -> str:
        """Check the code and return where to send the user afterwards.

        Returns safe_redirect(next_url) on success; errors are those of
        check(), and a wrong code raises PermissionError.
        """
        if not self.check(email, code, now):
            raise PermissionError("wrong verification code")
        return safe_redirect(next_url)

    def is_verified(self, email: str) -> bool:
        """Return True when the address has been verified."""
        return normalize_email(email) in self.verified
