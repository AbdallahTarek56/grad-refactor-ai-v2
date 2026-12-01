"""Repository mirrors: keep local bare copies of upstream git repositories up to date.

Mirrors are listed in a JSON config ({"mirrors": [{"name": ..., "url": ...}]}). A remote
URL must use a scheme in ALLOWED_SCHEMES and a host in ALLOWED_HOSTS, and its path must
end in ".git". Each mirror lives in a folder named after it inside the mirror root; names
are 1 to MAX_NAME characters and must not lead outside that root. git is always run with an
argument list through the injected runner (subprocess.run by default), never through a
shell, and the remote URL is placed after "--" so it cannot be read as an option. A mirror
is synced at most once per MIN_SYNC_GAP.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

ALLOWED_SCHEMES = frozenset({"https", "ssh"})
ALLOWED_HOSTS = frozenset({"github.com", "gitlab.com", "git.example.org"})
MAX_NAME = 64
MAX_CONFIG_BYTES = 64_000
MAX_MIRRORS = 100
MIN_SYNC_GAP = timedelta(minutes=10)


@dataclass
class Mirror:
    name: str
    url: str
    path: Path
    cloned: bool = False
    last_synced: datetime | None = None
    head: str = ""


def check_remote(url: str) -> str:
    """Return url unchanged when it is an allowed git remote.

    The scheme must be in ALLOWED_SCHEMES, the host in ALLOWED_HOSTS and the path must end
    with ".git"; otherwise ValueError.
    """
    parts = urlsplit(url)
    if parts.scheme not in ALLOWED_SCHEMES:
        raise ValueError(f"scheme {parts.scheme!r} is not allowed")
    if parts.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"host {parts.hostname!r} is not allowed")
    if not parts.path.endswith(".git") or len(parts.path) < 6:
        raise ValueError("remote path must name a .git repository")
    return url


def parse_config(text: str) -> list[tuple[str, str]]:
    """Return the (name, url) pairs of a JSON mirror config.

    Text longer than MAX_CONFIG_BYTES, invalid JSON or a config without a "mirrors" list of
    objects with string "name" and "url" raises ValueError.
    """
    if len(text.encode()) > MAX_CONFIG_BYTES:
        raise ValueError("config file is too large")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"config is not valid JSON: {error.msg}") from error
    if not isinstance(data, dict) or not isinstance(data.get("mirrors"), list):
        raise ValueError('config needs a "mirrors" list')
    pairs = []
    for entry in data["mirrors"]:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in ("name", "url")):
            raise ValueError("each mirror needs a string name and url")
        pairs.append((entry["name"], entry["url"]))
    return pairs


class MirrorManager:
    """The mirrors kept under one root folder."""

    def __init__(self, root: str | Path, runner: Callable[..., object] = subprocess.run) -> None:
        self.root = Path(root).resolve()
        self.runner = runner
        self.mirrors: dict[str, Mirror] = {}

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the mirror folder")
        if path == self.root:
            raise ValueError("a mirror needs its own folder")
        return path

    def _get(self, name: str) -> Mirror:
        if name not in self.mirrors:
            raise KeyError(f"no mirror named {name!r}")
        return self.mirrors[name]

    def add(self, name: str, url: str) -> Mirror:
        """Register a mirror (not cloned yet) and return it.

        An empty or too long name, a duplicate name, more than MAX_MIRRORS mirrors, a name
        outside the root or a remote rejected by check_remote raises ValueError.
        """
        if not name or len(name) > MAX_NAME:
            raise ValueError("mirror name must be 1 to 64 characters")
        if name in self.mirrors:
            raise ValueError(f"mirror {name!r} already exists")
        if len(self.mirrors) >= MAX_MIRRORS:
            raise ValueError("too many mirrors")
        mirror = Mirror(name, check_remote(url), self._path_for(name))
        self.mirrors[name] = mirror
        return mirror

    def load_config(self, text: str) -> list[str]:
        """Add every mirror of a JSON config (see parse_config) and return their names in order."""
        return [self.add(name, url).name for name, url in parse_config(text)]

    def clone(self, name: str, now: datetime) -> Mirror:
        """Create the bare mirror with `git clone --mirror` and record its head; ValueError if already cloned."""
        mirror = self._get(name)
        if mirror.cloned:
            raise ValueError(f"mirror {name!r} is already cloned")
        self.runner(["git", "clone", "--mirror", "--", mirror.url, str(mirror.path)], check=True)
        mirror.cloned = True
        self._record_sync(mirror, now)
        return mirror

    def sync(self, name: str, now: datetime) -> bool:
        """Fetch updates for a cloned mirror and return True, or False when synced within MIN_SYNC_GAP.

        A mirror that is not cloned yet raises ValueError.
        """
        mirror = self._get(name)
        if not mirror.cloned:
            raise ValueError(f"mirror {name!r} is not cloned yet")
        if mirror.last_synced and now - mirror.last_synced < MIN_SYNC_GAP:
            return False
        self.runner(["git", "-C", str(mirror.path), "remote", "update", "--prune"], check=True)
        self._record_sync(mirror, now)
        return True

    def set_remote(self, name: str, url: str) -> None:
        """Point a mirror at a new allowed remote (ValueError otherwise), updating git when it is cloned."""
        mirror = self._get(name)
        url = check_remote(url)
        if mirror.cloned:
            self.runner(["git", "-C", str(mirror.path), "remote", "set-url", "origin", "--", url], check=True)
        mirror.url = url

    def _record_sync(self, mirror: Mirror, now: datetime) -> None:
        result = self.runner(
            ["git", "-C", str(mirror.path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        )
        mirror.head = str(getattr(result, "stdout", "")).strip()
        mirror.last_synced = now

    def due(self, now: datetime) -> list[str]:
        """Return the names of cloned mirrors whose last sync is at least MIN_SYNC_GAP old, sorted."""
        names = []
        for mirror in self.mirrors.values():
            if mirror.cloned and (mirror.last_synced is None or now - mirror.last_synced >= MIN_SYNC_GAP):
                names.append(mirror.name)
        return sorted(names)
