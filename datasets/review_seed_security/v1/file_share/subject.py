"""File sharing: uploads under one storage folder, file owners and share links.

Every stored file has an owner. Names are relative paths ("reports/q1.pdf")
of at most MAX_NAME_LENGTH characters that must stay inside the storage
folder; only ALLOWED_SUFFIXES may be uploaded and one file holds at most
MAX_UPLOAD_BYTES. The owner can read, replace, delete and share a file; other
users get PermissionError. A share link is a random token valid for LINK_TTL
(up to and including its expiry); a file has at most MAX_LINKS_PER_FILE open
links. Anyone holding a link can download the file until it expires, the
owner revokes it, or the file is deleted.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_NAME_LENGTH = 200
LINK_TOKEN_BYTES = 24
LINK_TTL = timedelta(days=7)
MAX_LINKS_PER_FILE = 3
ALLOWED_SUFFIXES = frozenset({".txt", ".pdf", ".png", ".jpg", ".csv", ".docx"})


@dataclass
class StoredFile:
    """Metadata of one uploaded file; links maps token -> expiry."""

    name: str
    owner: str
    size: int
    uploaded_at: datetime
    links: dict[str, datetime] = field(default_factory=dict)


@dataclass
class ShareLink:
    token: str
    name: str
    expires_at: datetime


class FileShare:
    """Files of many users in one storage folder, with owner checks and share links."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.files: dict[str, StoredFile] = {}
        self._link_index: dict[str, str] = {}

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the storage folder")
        return path

    def _key(self, name: str) -> str:
        return self._path_for(name).relative_to(self.root).as_posix()

    def _owned(self, user: str, name: str) -> StoredFile:
        stored = self.files[self._key(name)]
        if stored.owner != user:
            raise PermissionError(f"only the owner of {stored.name} can do that")
        return stored

    def upload(self, user: str, name: str, data: bytes, now: datetime) -> StoredFile:
        """Write data to name, record user as its owner and return the metadata.

        Raises ValueError for an empty or too long name, a suffix not in
        ALLOWED_SUFFIXES, a name outside the storage folder or more than
        MAX_UPLOAD_BYTES of data, and PermissionError when the name belongs to
        another user. Replacing one's own file keeps its share links.
        """
        if not name or len(name) > MAX_NAME_LENGTH:
            raise ValueError("file name is empty or too long")
        if Path(name).suffix.lower() not in ALLOWED_SUFFIXES:
            raise ValueError(f"file type of {name!r} is not allowed")
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("file is larger than the upload limit")
        path = self._path_for(name)
        key = path.relative_to(self.root).as_posix()
        existing = self.files.get(key)
        if existing is not None and existing.owner != user:
            raise PermissionError(f"{key} belongs to another user")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        stored = StoredFile(key, user, len(data), now)
        if existing is not None:
            stored.links = existing.links
        self.files[key] = stored
        return stored

    def download(self, user: str, name: str) -> bytes:
        """Return the content of the user's own file name.

        Raises KeyError for an unknown file, ValueError for a name outside the
        folder and PermissionError when user is not the owner.
        """
        stored = self._owned(user, name)
        return self._path_for(stored.name).read_bytes()

    def delete(self, user: str, name: str) -> None:
        """Delete the user's own file and all of its share links (errors as in download)."""
        stored = self._owned(user, name)
        self._path_for(stored.name).unlink(missing_ok=True)
        for token in stored.links:
            self._link_index.pop(token, None)
        del self.files[stored.name]

    def list_files(self, user: str) -> list[str]:
        """Return the names of the files owned by user, sorted."""
        return sorted(key for key, stored in self.files.items() if stored.owner == user)

    def _drop_expired(self, stored: StoredFile, now: datetime) -> None:
        for token, expires_at in list(stored.links.items()):
            if now > expires_at:
                del stored.links[token]
                self._link_index.pop(token, None)

    def create_link(self, user: str, name: str, now: datetime) -> ShareLink:
        """Create a share link for the user's own file, valid until now + LINK_TTL.

        Expired links of the file are dropped first. Raises ValueError when the
        file already has MAX_LINKS_PER_FILE open links; other errors as in download.
        """
        stored = self._owned(user, name)
        self._drop_expired(stored, now)
        if len(stored.links) >= MAX_LINKS_PER_FILE:
            raise ValueError(f"{stored.name} already has {MAX_LINKS_PER_FILE} open links")
        token = secrets.token_urlsafe(LINK_TOKEN_BYTES)
        stored.links[token] = now + LINK_TTL
        self._link_index[token] = stored.name
        return ShareLink(token, stored.name, now + LINK_TTL)

    def open_link(self, token: str, now: datetime) -> bytes:
        """Return the content of the file a share link points to.

        Raises KeyError for an unknown or revoked token and ValueError for an
        expired one (which is then dropped).
        """
        stored = self.files[self._link_index[token]]
        self._drop_expired(stored, now)
        if token not in stored.links:
            raise ValueError("share link has expired")
        return self._path_for(stored.name).read_bytes()

    def revoke_link(self, user: str, token: str) -> None:
        """Revoke a share link of the user's own file.

        Raises KeyError for an unknown token and PermissionError when the file
        belongs to someone else.
        """
        stored = self._owned(user, self._link_index[token])
        del stored.links[token]
        del self._link_index[token]
