"""Documents attached to claims: photos, repair invoices, police reports."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

CLAIM_NUMBER = re.compile(r"[A-Z]{2,4}-\d{4}-\d{5}")


def checksum(content: bytes) -> str:
    """Fingerprint of a file's bytes, used to spot the same file uploaded twice."""
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


class DocumentStore:
    """Keeps uploaded files on disk, one folder per claim."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._seen: dict[str, set[str]] = {}

    def save(self, claim_number: str, filename: str, content: bytes) -> Path:
        """Store an uploaded file in the claim's folder and return where it went.

        The claimant chooses ``filename``; whatever it says, the file is written
        inside the claim's own folder.
        """
        folder = self._folder(claim_number).resolve()
        target = (folder / filename).resolve()
        if target.parent != folder:
            raise ValueError(f"file name {filename!r} leaves the claim folder")
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        self._seen.setdefault(claim_number, set()).add(checksum(content))
        return target

    def is_duplicate(self, claim_number: str, content: bytes) -> bool:
        """Return True when the same bytes were already uploaded for this claim."""
        return checksum(content) in self._seen.get(claim_number, set())

    def files(self, claim_number: str) -> list[str]:
        """Names of the files stored for a claim, sorted."""
        folder = self._folder(claim_number)
        if not folder.is_dir():
            return []
        return sorted(p.name for p in folder.iterdir() if p.is_file())

    def _folder(self, claim_number: str) -> Path:
        """The folder of one claim; claim numbers come from intake, e.g. CL-2025-00001."""
        if not CLAIM_NUMBER.fullmatch(claim_number):
            raise ValueError(f"not a claim number: {claim_number!r}")
        return self._root / claim_number

    def size(self, claim_number: str) -> int:
        """Total bytes stored for a claim."""
        folder = self._folder(claim_number)
        if not folder.is_dir():
            return 0
        return sum(p.stat().st_size for p in folder.iterdir() if p.is_file())
