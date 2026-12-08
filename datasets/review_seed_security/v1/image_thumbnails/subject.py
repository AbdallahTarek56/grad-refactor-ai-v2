"""Thumbnail commands for uploaded images (ImageMagick `convert`), as quoted shell strings.

Sources are files inside the upload folder with an extension in
ALLOWED_EXTENSIONS and at most MAX_SOURCE_BYTES. A size is either a preset
name from ALLOWED_SIZES or a width in pixels from MIN_EDGE to MAX_EDGE.
The thumbnail of "albums/cat.png" at width 256 is written to
"<upload>/THUMB_DIR/albums/cat-256.jpg". The command fits the image into a
width x width box, strips metadata and saves a JPEG at JPEG_QUALITY; every
path in it goes through shlex.quote. A batch manifest is a JSON list of
{"file": ..., "size": ...} objects, at most MAX_BATCH of them.
"""

from __future__ import annotations

import json
import shlex
from collections.abc import Callable
from pathlib import Path

ALLOWED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})
ALLOWED_SIZES = {"small": 64, "medium": 256, "large": 1024}
MIN_EDGE = 16
MAX_EDGE = 2048
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_BATCH = 50
JPEG_QUALITY = 82
THUMB_DIR = "thumbs"


def resolve_width(size: str | int) -> int:
    """Return the width in pixels for a preset name or an explicit width.

    Raises ValueError for an unknown preset, a value that is neither a str
    nor an int (bools included), or a width outside
    MIN_EDGE..MAX_EDGE.
    """
    if isinstance(size, bool) or not isinstance(size, (str, int)):
        raise ValueError("size must be a preset name or a width")
    if isinstance(size, str):
        if size not in ALLOWED_SIZES:
            raise ValueError(f"unknown size preset {size!r}")
        return ALLOWED_SIZES[size]
    if size < MIN_EDGE or size > MAX_EDGE:
        raise ValueError(f"width must be within {MIN_EDGE}..{MAX_EDGE}")
    return size


class ThumbnailBuilder:
    """Builds (and optionally runs) thumbnail commands for one upload folder."""

    def __init__(self, upload_dir: str | Path, runner: Callable[..., object] | None = None) -> None:
        self.root = Path(upload_dir).resolve()
        self.runner = runner

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the upload folder")
        return path

    def source_path(self, name: str) -> Path:
        """Return the checked path of an uploaded image.

        Raises ValueError when name is outside the upload folder, inside the
        thumbnail folder, has an extension not in ALLOWED_EXTENSIONS or is larger
        than MAX_SOURCE_BYTES, and FileNotFoundError when it is not a file.
        """
        path = self._path_for(name)
        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError(f"{name!r} is not an allowed image type")
        if path.is_relative_to(self.root / THUMB_DIR):
            raise ValueError("thumbnails cannot be used as sources")
        if not path.is_file():
            raise FileNotFoundError(name)
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError(f"{name!r} is larger than the source limit")
        return path

    def thumb_path(self, name: str, width: int) -> Path:
        """Return where the thumbnail of name at width goes (ValueError outside the folder)."""
        relative = self._path_for(name).relative_to(self.root)
        return self.root / THUMB_DIR / relative.parent / f"{relative.stem}-{width}.jpg"

    def command(self, name: str, size: str | int) -> str:
        """Return the convert command line for one thumbnail; errors as in source_path and resolve_width."""
        width = resolve_width(size)
        src = self.source_path(name)
        dst = self.thumb_path(name, width)
        box = f"{width}x{width}"
        return (
            f"convert {shlex.quote(src.as_posix())} -auto-orient -thumbnail {box} "
            f"-strip -quality {JPEG_QUALITY} {shlex.quote(dst.as_posix())}"
        )

    def generate(self, name: str, size: str | int) -> Path:
        """Create the thumbnail folder, run the command through the runner and return the thumbnail path.

        The runner is called as runner(command, shell=True, check=True).
        Raises RuntimeError when no runner was given; other errors as in command.
        """
        if self.runner is None:
            raise RuntimeError("no command runner configured")
        command = self.command(name, size)
        dst = self.thumb_path(name, resolve_width(size))
        dst.parent.mkdir(parents=True, exist_ok=True)
        self.runner(command, shell=True, check=True)
        return dst

    def plan_batch(self, manifest: str) -> list[str]:
        """Return one command per entry of a JSON manifest, in order.

        Raises ValueError when the manifest is not JSON, not a list of at most
        MAX_BATCH objects with a string "file" and a "size", or when any entry
        is invalid (no partial plans); FileNotFoundError for a missing source.
        """
        try:
            entries = json.loads(manifest)
        except json.JSONDecodeError as error:
            raise ValueError("manifest is not valid JSON") from error
        if not isinstance(entries, list) or len(entries) > MAX_BATCH:
            raise ValueError(f"manifest must be a list of at most {MAX_BATCH} entries")
        commands = []
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
                raise ValueError("each entry needs a string 'file'")
            if "size" not in entry:
                raise ValueError("each entry needs a 'size'")
            commands.append(self.command(entry["file"], entry["size"]))
        return commands

    def existing_thumbnails(self, name: str) -> list[str]:
        """Return the file names of thumbnails already made for name, sorted."""
        relative = self._path_for(name).relative_to(self.root)
        folder = self.root / THUMB_DIR / relative.parent
        if not folder.is_dir():
            return []
        prefix = f"{relative.stem}-"
        return sorted(
            p.name for p in folder.iterdir() if p.name.startswith(prefix) and p.suffix == ".jpg"
        )
