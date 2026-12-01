"""Short links stored in sqlite.

A signed-in user shortens a target URL and gets a code of CODE_LENGTH
characters drawn from CODE_ALPHABET (no look-alike characters). Targets
must use a scheme in ALLOWED_SCHEMES and must not point at a host in
BLOCKED_HOSTS or at the shortener itself, so links cannot be chained or used
to reach internal pages. Owners may choose their own alias of
MIN_ALIAS..MAX_ALIAS letters, digits or dashes. Only the owner of a link may
change or delete it; every visit is counted. The preview page shows the
target, HTML-escaped, before the visitor follows it.
"""

from __future__ import annotations

import html
import secrets
import sqlite3
from dataclasses import dataclass
from urllib.parse import urlsplit

CODE_LENGTH = 7
CODE_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_CODE_TRIES = 5
MIN_ALIAS = 4
MAX_ALIAS = 32
MAX_URL_LENGTH = 2048
MAX_LINKS_PER_OWNER = 500
SHORT_HOST = "sho.rt"
ALLOWED_SCHEMES = ("http", "https")
BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "169.254.169.254", SHORT_HOST})


@dataclass
class Link:
    code: str
    target: str
    owner: str
    visits: int


def check_target(url: str) -> str:
    """Return url when it may be shortened.

    Raises ValueError for an over-long URL, a scheme outside ALLOWED_SCHEMES,
    a missing host, or a host in BLOCKED_HOSTS.
    """
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise ValueError("URL is too long")
    parts = urlsplit(url)
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError(f"scheme {parts.scheme!r} is not allowed")
    host = (parts.hostname or "").rstrip(".")
    if not host:
        raise ValueError("URL has no host")
    if host in BLOCKED_HOSTS:
        raise ValueError(f"links to {host} are not allowed")
    return url


def check_alias(alias: str) -> str:
    """Return alias when it is MIN_ALIAS..MAX_ALIAS ASCII letters, digits or dashes (ValueError otherwise)."""
    if not MIN_ALIAS <= len(alias) <= MAX_ALIAS:
        raise ValueError("alias length is out of range")
    if not alias.isascii() or not alias.replace("-", "").isalnum():
        raise ValueError("alias may only hold letters, digits and dashes")
    return alias


def new_code() -> str:
    """Return a random code of CODE_LENGTH characters from CODE_ALPHABET."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def render_preview(link: Link) -> str:
    """Return the HTML preview page of a link, with the target escaped."""
    target = html.escape(link.target)
    return (
        f"<h1>{SHORT_HOST}/{html.escape(link.code)}</h1>"
        f'<p>This link goes to <a href="{target}" rel="noopener nofollow">{target}</a></p>'
    )


class Shortener:
    """All short links of the service."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE links (code TEXT PRIMARY KEY, target TEXT NOT NULL, owner TEXT NOT NULL, visits INTEGER NOT NULL DEFAULT 0)"
        )

    def _require_owner(self, link: Link, user: str) -> None:
        if link.owner != user:
            raise PermissionError("only the owner can change this link")

    def _insert(self, code: str, target: str, owner: str) -> bool:
        try:
            self.conn.execute("INSERT INTO links (code, target, owner) VALUES (?, ?, ?)", (code, target, owner))
        except sqlite3.IntegrityError:
            return False
        self.conn.commit()
        return True

    def get(self, code: str) -> Link:
        """Return the link for code; KeyError if there is none."""
        row = self.conn.execute("SELECT code, target, owner, visits FROM links WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise KeyError(code)
        return Link(*row)

    def shorten(self, owner: str, url: str, alias: str | None = None) -> str:
        """Store a link from owner to url and return its code.

        With alias the code is that alias (ValueError when it is malformed or
        taken); otherwise a random code is drawn, retrying up to
        MAX_CODE_TRIES times. Raises ValueError for a bad target, an empty
        owner or an owner who has MAX_LINKS_PER_OWNER links.
        """
        if not owner:
            raise ValueError("sign in to shorten links")
        target = check_target(url)
        if len(self.links_of(owner)) >= MAX_LINKS_PER_OWNER:
            raise ValueError("link limit reached")
        if alias is not None:
            if not self._insert(check_alias(alias), target, owner):
                raise ValueError(f"alias {alias!r} is taken")
            return alias
        for _ in range(MAX_CODE_TRIES):
            code = new_code()
            if self._insert(code, target, owner):
                return code
        raise RuntimeError("could not find a free code")

    def resolve(self, code: str) -> str:
        """Count a visit and return the target URL (KeyError for an unknown code)."""
        link = self.get(code)
        self.conn.execute("UPDATE links SET visits = visits + 1 WHERE code = ?", (link.code,))
        self.conn.commit()
        return link.target

    def retarget(self, user: str, code: str, url: str) -> None:
        """Point the link at url. Owner only (PermissionError); ValueError for a bad target."""
        link = self.get(code)
        self._require_owner(link, user)
        target = check_target(url)
        self.conn.execute("UPDATE links SET target = ? WHERE code = ?", (target, link.code))
        self.conn.commit()

    def delete(self, user: str, code: str) -> None:
        """Delete the link. Owner only (PermissionError); KeyError for an unknown code."""
        link = self.get(code)
        self._require_owner(link, user)
        self.conn.execute("DELETE FROM links WHERE code = ?", (link.code,))
        self.conn.commit()

    def links_of(self, owner: str) -> list[Link]:
        """Return the owner's links, most visited first, then by code."""
        rows = self.conn.execute("SELECT code, target, owner, visits FROM links WHERE owner = ? ORDER BY visits DESC, code", (owner,)).fetchall()
        return [Link(*row) for row in rows]
