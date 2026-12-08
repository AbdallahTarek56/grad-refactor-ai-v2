"""Signed, expiring download links for files in a downloads folder.

A link looks like /dl/<path>?exp=<unix seconds>&id=<link id>&sig=<hex>. The
signature is HMAC-SHA256 over "path|exp|id" with the server key, so a visitor
cannot change the file, stretch the expiry or forge a link id. Links live for
at most MAX_TTL, may be used MAX_DOWNLOADS times and can be revoked by the user
who created them. Only files with a suffix in ALLOWED_SUFFIXES that lie inside
the downloads folder are ever served.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

ALLOWED_SUFFIXES = frozenset({".pdf", ".zip", ".csv", ".png", ".mp3"})
DEFAULT_TTL = timedelta(hours=24)
MAX_TTL = timedelta(days=7)
MIN_KEY_BYTES = 32
LINK_ID_BYTES = 9
MAX_DOWNLOADS = 5
MAX_SERVE_BYTES = 50 * 1024 * 1024
LINK_PREFIX = "/dl/"


@dataclass(frozen=True)
class SignedLink:
    path: str
    expires: int
    link_id: str
    signature: str

    def url(self) -> str:
        """Return the link as a URL path with query string."""
        query = urlencode({"exp": self.expires, "id": self.link_id, "sig": self.signature})
        return f"{LINK_PREFIX}{quote(self.path)}?{query}"


def parse_link(url: str) -> SignedLink:
    """Split a link URL into its parts; ValueError when it is not a well-formed link."""
    parts = urlsplit(url)
    if not parts.path.startswith(LINK_PREFIX):
        raise ValueError("not a download link")
    query = parse_qs(parts.query)
    if any(len(query.get(key, [])) != 1 for key in ("exp", "id", "sig")):
        raise ValueError("link needs exactly one exp, id and sig")
    if not query["exp"][0].isdigit():
        raise ValueError("bad expiry")
    path = unquote(parts.path[len(LINK_PREFIX):])
    return SignedLink(path, int(query["exp"][0]), query["id"][0], query["sig"][0])


class DownloadService:
    """Creates and checks signed links for one downloads folder."""

    def __init__(self, root: str | Path, key: bytes) -> None:
        if len(key) < MIN_KEY_BYTES:
            raise ValueError("signing key must be at least 32 bytes")
        self.root = Path(root).resolve()
        self.key = key
        self.owners: dict[str, str] = {}
        self.uses: dict[str, int] = {}
        self.revoked: set[str] = set()

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the downloads folder")
        return path

    def _sign(self, path: str, expires: int, link_id: str) -> str:
        message = f"{path}|{expires}|{link_id}".encode("utf-8")
        return hmac.new(self.key, message, hashlib.sha256).hexdigest()

    def _servable(self, name: str) -> Path:
        path = self._path_for(name)
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            raise ValueError(f"{path.suffix!r} files cannot be downloaded")
        if not path.is_file():
            raise FileNotFoundError(name)
        return path

    def create(self, user: str, name: str, now: datetime, ttl: timedelta = DEFAULT_TTL) -> SignedLink:
        """Create a link to a file in the downloads folder for user.

        Raises ValueError for a ttl that is not positive or longer than MAX_TTL,
        a path outside the folder or a suffix that is not allowed, and
        FileNotFoundError for a missing file.
        """
        if ttl <= timedelta(0) or ttl > MAX_TTL:
            raise ValueError("ttl must be positive and at most 7 days")
        path = self._servable(name)
        relative = path.relative_to(self.root).as_posix()
        expires = int((now + ttl).timestamp())
        link_id = secrets.token_urlsafe(LINK_ID_BYTES)
        self.owners[link_id] = user
        return SignedLink(relative, expires, link_id, self._sign(relative, expires, link_id))

    def verify(self, link: SignedLink, now: datetime) -> Path:
        """Return the file a link points to after checking it.

        Raises PermissionError for a wrong signature, an expired, revoked or used
        up link, and ValueError/FileNotFoundError like create() for the file.
        """
        expected = self._sign(link.path, link.expires, link.link_id)
        if not hmac.compare_digest(expected, link.signature):
            raise PermissionError("link signature is wrong")
        if now.timestamp() >= link.expires:
            raise PermissionError("link has expired")
        if link.link_id in self.revoked:
            raise PermissionError("link was revoked")
        if self.uses.get(link.link_id, 0) >= MAX_DOWNLOADS:
            raise PermissionError("link was used too often")
        return self._servable(link.path)

    def download(self, url: str, now: datetime) -> bytes:
        """Check a link URL, count one use and return the file's bytes.

        Raises the errors of parse_link() and verify(), and ValueError for a
        file larger than MAX_SERVE_BYTES.
        """
        link = parse_link(url)
        path = self.verify(link, now)
        if path.stat().st_size > MAX_SERVE_BYTES:
            raise ValueError("file is too large to serve")
        self.uses[link.link_id] = self.uses.get(link.link_id, 0) + 1
        return path.read_bytes()

    def revoke(self, user: str, link_id: str) -> None:
        """Revoke a link; KeyError for an unknown id, PermissionError when user did not create it."""
        owner = self.owners[link_id]
        if owner != user:
            raise PermissionError("only the creator can revoke a link")
        self.revoked.add(link_id)

    def links_by(self, user: str) -> list[str]:
        """Return the ids of the links user created that are not revoked."""
        return [i for i, owner in self.owners.items() if owner == user and i not in self.revoked]
