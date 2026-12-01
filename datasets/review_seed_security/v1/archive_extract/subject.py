"""Archive intake for a document portal: checking and unpacking uploaded zip files.

Rules of the application:
- An upload is unpacked into one target folder. Every member path is resolved against
  that folder and must stay inside it ("../x", "/etc/x" and "C:/x" are refused).
- Only regular files with a suffix in ALLOWED_SUFFIXES are accepted; symbolic links are
  refused. Directory entries are skipped.
- An archive may hold at most max_members files and max_total_bytes uncompressed bytes;
  a single member may not expand more than MAX_RATIO times its compressed size.
- The whole plan is checked before anything is written, so a bad member leaves the
  target folder untouched.
- The uploader can send the archive's SHA-256; it is compared in constant time.
- An optional manifest.json member describes the upload and is parsed with json.loads.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_MEMBERS = 200
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_RATIO = 100
CHUNK_BYTES = 64 * 1024
MANIFEST_NAME = "manifest.json"
ALLOWED_SUFFIXES = frozenset({".txt", ".csv", ".json", ".md", ".pdf", ".png", ".jpg"})
SYMLINK_MODE = 0o120000


@dataclass(frozen=True)
class PlannedMember:
    name: str
    target: Path
    size: int


def file_sha256(path: str | Path) -> str:
    """Return the hex SHA-256 of a file, read in CHUNK_BYTES pieces."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _open(archive: str | Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(archive)
    except zipfile.BadZipFile as error:
        raise ValueError(f"{Path(archive).name} is not a zip archive") from error


def _check_member(info: zipfile.ZipInfo) -> None:
    if (info.external_attr >> 16) & 0o170000 == SYMLINK_MODE:
        raise ValueError(f"{info.filename!r} is a symbolic link")
    if Path(info.filename).suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError(f"{info.filename!r} has a file type that is not accepted")
    if info.file_size > MAX_RATIO * max(info.compress_size, 1):
        raise ValueError(f"{info.filename!r} expands too much")


class ArchiveExtractor:
    """Unpacks uploaded zip archives into one target folder."""

    def __init__(
        self, target_dir: str | Path, max_members: int = MAX_MEMBERS, max_total_bytes: int = MAX_TOTAL_BYTES
    ) -> None:
        if max_members < 1 or max_total_bytes < 1:
            raise ValueError("limits must be positive")
        self.root = Path(target_dir).resolve()
        self.max_members = max_members
        self.max_total_bytes = max_total_bytes

    def target_for(self, name: str) -> Path:
        """Return where member name would be written; ValueError when it lands outside the folder."""
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the target folder")
        return path

    def verify(self, archive: str | Path, expected_sha256: str) -> None:
        """Raise ValueError unless the archive's SHA-256 equals expected_sha256 (hex, any case)."""
        if not expected_sha256:
            raise ValueError("a checksum is required")
        if not hmac.compare_digest(file_sha256(archive), expected_sha256.lower()):
            raise ValueError("checksum does not match the upload")

    def plan(self, archive: str | Path) -> list[PlannedMember]:
        """Return the files that extract() would write, in archive order, without writing.

        Raises ValueError for a file that is not a zip, more than max_members files,
        more than max_total_bytes in total, two members with the same target, or any
        member that is a symlink, has a refused suffix, expands too much or would
        land outside the target folder.
        """
        with _open(archive) as zf:
            infos = [info for info in zf.infolist() if not info.is_dir()]
        if len(infos) > self.max_members:
            raise ValueError(f"archive holds more than {self.max_members} files")
        if sum(info.file_size for info in infos) > self.max_total_bytes:
            raise ValueError("archive is too large when unpacked")
        planned: list[PlannedMember] = []
        for info in infos:
            _check_member(info)
            planned.append(PlannedMember(info.filename, self.target_for(info.filename), info.file_size))
        if len({member.target for member in planned}) != len(planned):
            raise ValueError("archive holds the same file twice")
        return planned

    def read_manifest(self, archive: str | Path) -> dict:
        """Return the parsed manifest.json member, or {} when the archive has none.

        Raises ValueError when the manifest is not UTF-8 JSON or not a JSON object.
        """
        with _open(archive) as zf:
            if MANIFEST_NAME not in zf.namelist():
                return {}
            raw = zf.read(MANIFEST_NAME)
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("manifest.json is not valid JSON") from error
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json must hold a JSON object")
        return manifest

    def extract(self, archive: str | Path, expected_sha256: str | None = None) -> list[Path]:
        """Check the archive (checksum when given, then plan()) and write its files.

        Returns the written paths in archive order. A member whose data turns out
        larger than its header says raises ValueError and is removed again.
        """
        if expected_sha256 is not None:
            self.verify(archive, expected_sha256)
        planned = self.plan(archive)
        written = []
        with _open(archive) as zf:
            for member in planned:
                member.target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member.name) as source, open(member.target, "wb") as out:
                    copied = _copy_limited(source, out, member.size)
                if copied > member.size:
                    member.target.unlink()
                    raise ValueError(f"{member.name!r} is larger than declared")
                written.append(member.target)
        return written


def _copy_limited(source, out, limit: int) -> int:
    copied = 0
    while chunk := source.read(CHUNK_BYTES):
        copied += len(chunk)
        if copied > limit:
            return copied
        out.write(chunk)
    return copied
