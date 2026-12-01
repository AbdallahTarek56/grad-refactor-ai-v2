"""Single sign-on: log users in through an external identity provider.

start_login() creates a random state and nonce for the visitor's browser,
remembers the page they wanted, and returns the provider's authorize URL. The
provider sends the browser back with ?state=...&code=...; callback() checks the
state in constant time (each state works once and only for STATE_TTL), trades
the code for the provider's JSON claims through an injected exchange function
and checks issuer, audience, nonce and expiry. On success it opens a session
and returns where to send the user: the saved page when safe_redirect() keeps
it, otherwise DEFAULT_REDIRECT.
"""

from __future__ import annotations

import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlencode, urlsplit

ALLOWED_REDIRECT_HOSTS = frozenset({"app.example.com", "docs.example.com"})
ALLOWED_ISSUERS = frozenset({"https://login.example.com"})
AUTHORIZE_URL = "https://login.example.com/authorize"
DEFAULT_REDIRECT = "/dashboard"
STATE_BYTES = 32
NONCE_BYTES = 16
SESSION_BYTES = 32
STATE_TTL = timedelta(minutes=10)
SESSION_TTL = timedelta(hours=12)
MAX_RESPONSE_BYTES = 8192
REQUIRED_CLAIMS = ("iss", "aud", "sub", "email", "nonce", "exp")


@dataclass(frozen=True)
class PendingLogin:
    state: str
    nonce: str
    next_url: str
    started: datetime


@dataclass(frozen=True)
class Session:
    subject: str
    email: str
    expires: datetime


def safe_redirect(target: str) -> str:
    """Return target when it is a relative path or an https URL on an allowed host, else DEFAULT_REDIRECT.

    Protocol-relative URLs ("//host/x") count as URLs on that host; backslashes
    and schemes other than https are refused.
    """
    if not target or "\\" in target:
        return DEFAULT_REDIRECT
    parts = urlsplit(target)
    if parts.scheme not in ("", "https"):
        return DEFAULT_REDIRECT
    if parts.netloc and parts.netloc not in ALLOWED_REDIRECT_HOSTS:
        return DEFAULT_REDIRECT
    if not parts.netloc and not target.startswith("/"):
        return DEFAULT_REDIRECT
    return target


def _expired(deadline: datetime, now: datetime) -> bool:
    return now >= deadline


def parse_claims(text: str) -> dict[str, object]:
    """Parse the provider's JSON response into a claims dict.

    Raises ValueError for a response over MAX_RESPONSE_BYTES, invalid JSON, a
    non-object or a missing claim from REQUIRED_CLAIMS.
    """
    if len(text.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise ValueError("provider response is too large")
    try:
        claims = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("provider response is not JSON") from None
    if not isinstance(claims, dict):
        raise ValueError("provider response is not an object")
    missing = [name for name in REQUIRED_CLAIMS if name not in claims]
    if missing:
        raise ValueError(f"missing claims {missing}")
    return claims


class SingleSignOn:
    """Login flow state and sessions for one client application (all times timezone-aware)."""

    def __init__(self, client_id: str, callback_url: str, exchange: Callable[[str], str]) -> None:
        if not client_id:
            raise ValueError("client_id is required")
        self.client_id = client_id
        self.callback_url = callback_url
        self.exchange = exchange
        self.pending: dict[str, PendingLogin] = {}
        self.sessions: dict[str, Session] = {}

    def start_login(self, browser_id: str, next_url: str, now: datetime) -> str:
        """Begin a login for a browser and return the provider URL to send it to.

        A new login replaces any unfinished one of the same browser.
        """
        state = secrets.token_urlsafe(STATE_BYTES)
        nonce = secrets.token_urlsafe(NONCE_BYTES)
        self.pending[browser_id] = PendingLogin(state, nonce, next_url, now)
        query = urlencode({
            "response_type": "code", "client_id": self.client_id,
            "redirect_uri": self.callback_url, "state": state, "nonce": nonce,
        })
        return f"{AUTHORIZE_URL}?{query}"

    def _take_pending(self, browser_id: str, state: str, now: datetime) -> PendingLogin:
        pending = self.pending.pop(browser_id, None)
        if pending is None or not hmac.compare_digest(pending.state, state):
            raise PermissionError("login state does not match")
        if _expired(pending.started + STATE_TTL, now):
            raise PermissionError("login took too long, start again")
        return pending

    def _check_claims(self, claims: dict[str, object], nonce: str, now: datetime) -> None:
        if claims["iss"] not in ALLOWED_ISSUERS:
            raise ValueError(f"unknown issuer {claims['iss']!r}")
        if claims["aud"] != self.client_id:
            raise ValueError("token is for another application")
        if not hmac.compare_digest(str(claims["nonce"]), nonce):
            raise PermissionError("nonce does not match")
        expires = claims["exp"]
        if not isinstance(expires, int) or _expired(datetime.fromtimestamp(expires, timezone.utc), now):
            raise PermissionError("identity token has expired")

    def callback(self, browser_id: str, state: str, code: str, now: datetime) -> tuple[str, str]:
        """Finish a login and return (session id, redirect target).

        Raises PermissionError for an unknown, wrong, reused or stale state, a
        wrong nonce or an expired token; ValueError for an empty code, a bad
        provider response, an issuer not in ALLOWED_ISSUERS or a wrong audience.
        """
        if not code:
            raise ValueError("provider sent no code")
        pending = self._take_pending(browser_id, state, now)
        claims = parse_claims(self.exchange(code))
        self._check_claims(claims, pending.nonce, now)
        session_id = secrets.token_urlsafe(SESSION_BYTES)
        self.sessions[session_id] = Session(str(claims["sub"]), str(claims["email"]), now + SESSION_TTL)
        return session_id, safe_redirect(pending.next_url)

    def session(self, session_id: str, now: datetime) -> Session:
        """Return a live session; KeyError for an unknown or expired session id."""
        session = self.sessions.get(session_id)
        if session is None or _expired(session.expires, now):
            raise KeyError("no such session")
        return session

    def logout(self, session_id: str) -> bool:
        """End a session; return False when it did not exist."""
        return self.sessions.pop(session_id, None) is not None

