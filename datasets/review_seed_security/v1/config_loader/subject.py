"""Application settings loaded from files in one config folder.

All settings files live under a single config folder; a name that resolves
outside it is refused. A file is either JSON (``*.json``) or a Python literal
(``*.cfg``, read with ast.literal_eval and never executed), at most
MAX_FILE_BYTES long, and must hold a mapping whose keys are all in
ALLOWED_KEYS. Each value must have the same type as its default and stay in
its range. When the folder has a signing key, every file needs a
``<name>.sig`` file next to it holding the HMAC-SHA256 hex digest of the file
bytes; files with a missing or wrong signature are refused.
"""

from __future__ import annotations

import ast
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from pathlib import Path

MAX_FILE_BYTES = 16_384
MAX_NAME_LENGTH = 80
MAX_WORKERS = 32
MIN_PORT = 1024
MAX_PORT = 65535
SIGNATURE_SUFFIX = ".sig"
ALLOWED_SUFFIXES = (".json", ".cfg")
ALLOWED_KEYS = frozenset({"app_name", "debug", "port", "workers", "log_level", "admins"})
LOG_LEVELS = ("debug", "info", "warning", "error")


@dataclass
class Settings:
    app_name: str = "app"
    debug: bool = False
    port: int = 8080
    workers: int = 2
    log_level: str = "info"
    admins: list[str] = field(default_factory=list)


DEFAULTS = Settings()


def parse_settings(text: str, suffix: str) -> dict:
    """Parse settings text as JSON (".json") or a Python literal (".cfg").

    Nothing is executed. Raises ValueError for an unsupported suffix, text
    that does not parse, or a result that is not a dict.
    """
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError(f"unsupported settings format {suffix!r}")
    try:
        data = json.loads(text) if suffix == ".json" else ast.literal_eval(text)
    except (ValueError, SyntaxError, TypeError, RecursionError) as error:
        raise ValueError(f"settings do not parse: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("settings must be a mapping")
    return data


def validate_settings(data: dict) -> dict:
    """Return data unchanged after checking every key and value.

    Raises ValueError for a key outside ALLOWED_KEYS, a value whose type
    differs from the default's, a port outside MIN_PORT..MAX_PORT, workers
    outside 1..MAX_WORKERS, an unknown log level or a non-string admin.
    """
    for key, value in data.items():
        if key not in ALLOWED_KEYS:
            raise ValueError(f"unknown setting {key!r}")
        if type(value) is not type(getattr(DEFAULTS, key)):
            raise ValueError(f"setting {key!r} has the wrong type")
    if not MIN_PORT <= data.get("port", DEFAULTS.port) <= MAX_PORT:
        raise ValueError("port out of range")
    if not 1 <= data.get("workers", DEFAULTS.workers) <= MAX_WORKERS:
        raise ValueError("workers out of range")
    if data.get("log_level", DEFAULTS.log_level) not in LOG_LEVELS:
        raise ValueError("unknown log level")
    if not all(isinstance(name, str) for name in data.get("admins", [])):
        raise ValueError("admins must be names")
    return data


def sign(key: bytes, content: bytes) -> str:
    """Return the HMAC-SHA256 hex digest of content under key."""
    return hmac.new(key, content, hashlib.sha256).hexdigest()


def verify_signature(key: bytes, content: bytes, signature: str) -> bool:
    """Return True when signature is the HMAC-SHA256 hex digest of content.

    The comparison takes the same time wherever the strings differ.
    """
    if not signature.isascii():
        return False
    return hmac.compare_digest(sign(key, content), signature.strip())


class ConfigFolder:
    """Settings files kept in one folder, optionally signed with a key."""

    def __init__(self, root: str | Path, signing_key: bytes | None = None) -> None:
        self.root = Path(root).resolve()
        self.signing_key = signing_key

    def _path_for(self, name: str) -> Path:
        if not name or len(name) > MAX_NAME_LENGTH:
            raise ValueError("settings file name is empty or too long")
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the config folder")
        return path

    def _read_bytes(self, path: Path) -> bytes:
        if not path.is_file():
            raise FileNotFoundError(f"no settings file {path.name!r}")
        data = path.read_bytes()
        if len(data) > MAX_FILE_BYTES:
            raise ValueError(f"{path.name!r} is larger than {MAX_FILE_BYTES} bytes")
        return data

    def _check_signature(self, path: Path, content: bytes) -> None:
        if self.signing_key is None:
            return
        sig_path = path.with_name(path.name + SIGNATURE_SUFFIX)
        signature = self._read_bytes(sig_path).decode("ascii", errors="replace")
        if not verify_signature(self.signing_key, content, signature):
            raise PermissionError(f"bad signature on {path.name!r}")

    def load_dict(self, name: str) -> dict:
        """Return the validated mapping stored in the file called name.

        Raises ValueError for a name outside the folder, an unsupported or
        oversized file or invalid settings, FileNotFoundError for a missing
        file and PermissionError for a missing or wrong signature when the
        folder has a signing key (a missing .sig file raises FileNotFoundError).
        """
        path = self._path_for(name)
        content = self._read_bytes(path)
        self._check_signature(path, content)
        text = content.decode("utf-8")
        return validate_settings(parse_settings(text, path.suffix))

    def load(self, *names: str) -> Settings:
        """Return Settings from the defaults overlaid by each named file in order.

        Errors are those of load_dict.
        """
        merged: dict = {}
        for name in names:
            merged.update(self.load_dict(name))
        return Settings(**merged)

    def save(self, name: str, data: dict) -> Path:
        """Validate data, write it as JSON to name and return the path.

        Only ".json" names can be written (ValueError otherwise). With a
        signing key the signature file is written as well.
        """
        path = self._path_for(name)
        if path.suffix != ".json":
            raise ValueError("settings are saved as JSON only")
        content = json.dumps(validate_settings(data), indent=2, sort_keys=True).encode("utf-8")
        if len(content) > MAX_FILE_BYTES:
            raise ValueError("settings are too large to save")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if self.signing_key is not None:
            sig_path = path.with_name(path.name + SIGNATURE_SUFFIX)
            sig_path.write_text(sign(self.signing_key, content), encoding="ascii")
        return path

    def list_files(self) -> list[str]:
        """Return the folder-relative names of all settings files, sorted."""
        found = []
        for path in self.root.rglob("*"):
            if path.is_file() and path.suffix in ALLOWED_SUFFIXES:
                found.append(path.relative_to(self.root).as_posix())
        return sorted(found)
