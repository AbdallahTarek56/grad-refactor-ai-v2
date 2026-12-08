"""Survey reports, insurance certificates and photos kept for each boat."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

_BOAT_ID = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,19}$")


def checksum(data: bytes) -> str:
    """Fingerprint of a file's contents, used to spot the same file uploaded twice."""
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


class DocumentStore:
    """Documents on disk, one folder per boat under ``root``."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _boat_dir(self, boat_id: str) -> Path:
        if not _BOAT_ID.match(boat_id):
            raise ValueError(f"invalid boat id: {boat_id!r}")
        return self.root / boat_id

    def save(self, boat_id: str, name: str, data: bytes) -> Path:
        """Store a document for a boat and return where it was written.

        Only the last part of ``name`` is kept, so an upload sent with a full
        client-side path still lands in the boat's folder.
        """
        filename = Path(name).name
        if filename in ("", ".", ".."):
            raise ValueError(f"invalid document name: {name!r}")
        folder = self._boat_dir(boat_id)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / filename
        target.write_bytes(data)
        return target

    def read(self, boat_id: str, name: str) -> bytes:
        """Return the contents of one of the boat's documents."""
        folder = self._boat_dir(boat_id).resolve()
        target = (folder / name).resolve()
        if target.parent != folder:
            raise ValueError(f"invalid document name: {name!r}")
        return target.read_bytes()

    def names(self, boat_id: str) -> list[str]:
        """Names of the boat's documents, sorted."""
        folder = self._boat_dir(boat_id)
        if not folder.is_dir():
            return []
        return sorted(path.name for path in folder.iterdir() if path.is_file())

    def duplicates(self, boat_id: str) -> list[list[str]]:
        """Groups of the boat's documents that have identical contents."""
        groups: dict[str, list[str]] = {}
        for name in self.names(boat_id):
            groups.setdefault(checksum(self.read(boat_id, name)), []).append(name)
        return [sorted(group) for group in groups.values() if len(group) > 1]
