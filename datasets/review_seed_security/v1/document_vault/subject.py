"""Per-user document storage with sharing and one-time download links.

Each user has a folder under the vault root; a document name may contain
subfolders but must stay inside that user's folder. Only files with an
extension in ALLOWED_EXTENSIONS and at most MAX_DOCUMENT_BYTES are accepted,
and a user may store at most MAX_DOCUMENTS_PER_USER of them. The owner can
read, share, unshare and delete a document; users it is shared with can only
read it. The owner can create a download link "<link id>.<secret>" that works
once, until LINK_TTL has passed.
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

MAX_DOCUMENT_BYTES = 2_000_000
MAX_DOCUMENTS_PER_USER = 100
MAX_USER_LENGTH = 32
LINK_ID_BYTES = 6
LINK_SECRET_BYTES = 24
LINK_TTL = timedelta(hours=1)
ALLOWED_EXTENSIONS = frozenset({".pdf", ".txt", ".docx", ".png", ".jpg"})


@dataclass
class Document:
    owner: str
    name: str
    size: int
    shared_with: set[str] = field(default_factory=set)


@dataclass
class DownloadLink:
    owner: str
    name: str
    secret: str
    expires: datetime


class DocumentVault:
    """Documents of all users, stored as files under one root folder."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.documents: dict[tuple[str, str], Document] = {}
        self.links: dict[str, DownloadLink] = {}

    def _user_root(self, user: str) -> Path:
        if not user or len(user) > MAX_USER_LENGTH or not user.isalnum():
            raise ValueError(f"invalid user name {user!r}")
        return self.root / user

    def _path_for(self, user: str, name: str) -> Path:
        user_root = self._user_root(user)
        path = (user_root / name).resolve()
        if not path.is_relative_to(user_root):
            raise ValueError(f"{name!r} is outside the user's folder")
        return path

    def _document(self, owner: str, name: str) -> Document:
        key = (owner, self._path_for(owner, name).relative_to(self.root / owner).as_posix())
        if key not in self.documents:
            raise KeyError(f"{owner}/{name}")
        return self.documents[key]

    def upload(self, user: str, name: str, data: bytes) -> Document:
        """Store data as the user's document name and return its record.

        Raises ValueError for a bad user name, a name outside the user's
        folder, an extension outside ALLOWED_EXTENSIONS, data larger than
        MAX_DOCUMENT_BYTES, or a new document past MAX_DOCUMENTS_PER_USER.
        Uploading an existing name replaces its content and keeps its shares.
        """
        path = self._path_for(user, name)
        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError(f"file type {path.suffix!r} is not accepted")
        if len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError("document is too large")
        key = (user, path.relative_to(self.root / user).as_posix())
        owned = sum(1 for owner, _ in self.documents if owner == user)
        if key not in self.documents and owned >= MAX_DOCUMENTS_PER_USER:
            raise ValueError("document limit reached")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        previous = self.documents.get(key)
        shares = previous.shared_with if previous else set()
        self.documents[key] = Document(user, key[1], len(data), shares)
        return self.documents[key]

    def read(self, user: str, owner: str, name: str) -> bytes:
        """Return the content of owner's document for user.

        Raises KeyError for an unknown document and PermissionError when user
        is neither the owner nor someone it is shared with.
        """
        doc = self._document(owner, name)
        if user != doc.owner and user not in doc.shared_with:
            raise PermissionError("this document is not shared with you")
        return self._path_for(owner, doc.name).read_bytes()

    def share(self, actor: str, owner: str, name: str, other: str) -> None:
        """Let other read the document. Only the owner may share (PermissionError)."""
        doc = self._document(owner, name)
        if actor != doc.owner:
            raise PermissionError("only the owner can share a document")
        self._user_root(other)
        doc.shared_with.add(other)

    def unshare(self, actor: str, owner: str, name: str, other: str) -> None:
        """Stop sharing the document with other (PermissionError unless actor is the owner)."""
        doc = self._document(owner, name)
        if actor != doc.owner:
            raise PermissionError("only the owner can unshare a document")
        doc.shared_with.discard(other)

    def delete(self, actor: str, owner: str, name: str) -> None:
        """Delete the document and its file. Only the owner may (PermissionError)."""
        doc = self._document(owner, name)
        if actor != doc.owner:
            raise PermissionError("only the owner can delete a document")
        self._path_for(owner, doc.name).unlink()
        del self.documents[(owner, doc.name)]

    def list_documents(self, user: str) -> list[str]:
        """Return the names of the user's own documents, sorted."""
        return sorted(name for owner, name in self.documents if owner == user)

    def create_link(self, actor: str, owner: str, name: str, now: datetime) -> str:
        """Return a one-time download link for the document, valid for LINK_TTL.

        PermissionError unless actor is the owner; KeyError for an unknown document.
        """
        doc = self._document(owner, name)
        if actor != doc.owner:
            raise PermissionError("only the owner can create a download link")
        link_id = secrets.token_hex(LINK_ID_BYTES)
        secret = secrets.token_urlsafe(LINK_SECRET_BYTES)
        self.links[link_id] = DownloadLink(owner, doc.name, secret, now + LINK_TTL)
        return f"{link_id}.{secret}"

    def redeem_link(self, token: str, now: datetime) -> bytes:
        """Return the document behind a download link and use the link up.

        Raises PermissionError for a malformed, unknown, used, expired or
        wrong link, and KeyError when the document was deleted meanwhile.
        """
        link_id, _, secret = token.partition(".")
        link = self.links.get(link_id)
        if link is None or not secret.isascii():
            raise PermissionError("invalid download link")
        if not hmac.compare_digest(link.secret, secret):
            raise PermissionError("invalid download link")
        del self.links[link_id]
        if now >= link.expires:
            raise PermissionError("download link has expired")
        doc = self._document(link.owner, link.name)
        return self._path_for(doc.owner, doc.name).read_bytes()
