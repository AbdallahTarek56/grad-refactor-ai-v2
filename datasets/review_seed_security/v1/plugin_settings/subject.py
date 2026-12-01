"""Plugin settings: one JSON file per plugin inside a settings folder.

A plugin named "seo" keeps its settings in <root>/seo.json; vendor plugins may
use a namespace such as "acme/seo" (stored in <root>/acme/seo.json). Every file
must stay inside the settings folder. Only keys in ALLOWED_KEYS can be stored,
string values are at most MAX_VALUE_LENGTH characters and a settings file is at
most MAX_FILE_BYTES bytes. Anyone may read settings; only admins may change,
import or reset them, and every change is kept in a change log.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ALLOWED_KEYS = frozenset({"enabled", "theme", "max_items", "api_timeout", "log_level", "label"})
ALLOWED_LOG_LEVELS = ("debug", "info", "warning", "error")
INTEGER_KEYS = ("max_items", "api_timeout")
MAX_FILE_BYTES = 4096
MAX_VALUE_LENGTH = 200
MAX_NAME_LENGTH = 64
MAX_TIMEOUT_SECONDS = 120
SETTINGS_SUFFIX = ".json"


@dataclass(frozen=True)
class User:
    name: str
    is_admin: bool = False


@dataclass(frozen=True)
class Change:
    when: datetime
    user: str
    plugin: str
    key: str
    old: object
    new: object


def check_value(key: str, value: object) -> None:
    """Raise ValueError unless key is an allowed setting and value fits its rules.

    Values must be bool, int or str; strings may hold at most MAX_VALUE_LENGTH
    characters, "api_timeout" must be 1..MAX_TIMEOUT_SECONDS and "log_level"
    one of ALLOWED_LOG_LEVELS.
    """
    if key not in ALLOWED_KEYS:
        raise ValueError(f"unknown setting {key!r}")
    if not isinstance(value, (bool, int, str)):
        raise ValueError(f"setting {key!r} must be a bool, int or str")
    if isinstance(value, str) and len(value) > MAX_VALUE_LENGTH:
        raise ValueError(f"setting {key!r} is too long")
    if key in INTEGER_KEYS and type(value) is not int:
        raise ValueError(f"setting {key!r} must be an integer")
    if key == "api_timeout" and not 1 <= value <= MAX_TIMEOUT_SECONDS:
        raise ValueError("api_timeout out of range")
    if key == "log_level" and value not in ALLOWED_LOG_LEVELS:
        raise ValueError(f"unknown log level {value!r}")


def parse_settings(text: str) -> dict[str, object]:
    """Parse a settings document (a JSON object) and check every key and value.

    Raises ValueError for text over MAX_FILE_BYTES, invalid JSON, a document
    that is not an object, or a key/value refused by check_value().
    """
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError("settings document is too large")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"settings are not valid JSON: {error.msg}") from None
    if not isinstance(data, dict):
        raise ValueError("settings must be a JSON object")
    for key, value in data.items():
        check_value(key, value)
    return data


class SettingsStore:
    """Reads and writes plugin settings files under one settings folder."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.changes: list[Change] = []

    def _path_for(self, plugin: str) -> Path:
        if not plugin or len(plugin) > MAX_NAME_LENGTH:
            raise ValueError("plugin name must be 1 to 64 characters")
        path = (self.root / f"{plugin}{SETTINGS_SUFFIX}").resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{plugin!r} is outside the settings folder")
        return path

    def _require_admin(self, user: User) -> None:
        if not user.is_admin:
            raise PermissionError("only admins can change plugin settings")

    def _write(self, plugin: str, settings: dict[str, object]) -> None:
        path = self._path_for(plugin)
        text = json.dumps(settings, sort_keys=True, indent=2)
        if len(text.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError("settings file would be too large")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def load(self, plugin: str) -> dict[str, object]:
        """Return the settings of a plugin, or {} when it has no settings file.

        Raises ValueError for a name outside the settings folder or a stored
        file that parse_settings() refuses.
        """
        path = self._path_for(plugin)
        if not path.exists():
            return {}
        return parse_settings(path.read_text(encoding="utf-8"))

    def get(self, plugin: str, key: str, default: object = None) -> object:
        """Return one setting of a plugin, or default when it is not set."""
        return self.load(plugin).get(key, default)

    def set_value(self, user: User, plugin: str, key: str, value: object, now: datetime) -> None:
        """Store one setting and log the change.

        Raises PermissionError for non-admins and ValueError for a key or value
        refused by check_value(). Setting the value a key already has logs nothing.
        """
        self._require_admin(user)
        check_value(key, value)
        settings = self.load(plugin)
        old = settings.get(key)
        if old == value and key in settings:
            return
        settings[key] = value
        self._write(plugin, settings)
        self.changes.append(Change(now, user.name, plugin, key, old, value))

    def import_settings(self, user: User, plugin: str, text: str, now: datetime) -> int:
        """Replace a plugin's settings with a JSON document and return the number of keys.

        The document is checked with parse_settings() before anything is written,
        so a bad document leaves the old file untouched. Raises PermissionError for
        non-admins and ValueError for a bad document.
        """
        self._require_admin(user)
        settings = parse_settings(text)
        old = self.load(plugin)
        self._write(plugin, settings)
        for key in sorted(set(old) | set(settings)):
            if old.get(key) != settings.get(key):
                self.changes.append(Change(now, user.name, plugin, key, old.get(key), settings.get(key)))
        return len(settings)

    def reset(self, user: User, plugin: str, now: datetime) -> bool:
        """Delete a plugin's settings file; return False when there was none.

        Raises PermissionError for non-admins.
        """
        self._require_admin(user)
        path = self._path_for(plugin)
        if not path.exists():
            return False
        path.unlink()
        self.changes.append(Change(now, user.name, plugin, "*", None, None))
        return True

    def export(self, plugin: str) -> str:
        """Return a plugin's settings as JSON text with sorted keys."""
        return json.dumps(self.load(plugin), sort_keys=True)

    def history(self, plugin: str) -> list[Change]:
        """Return the logged changes of one plugin, oldest first."""
        return [change for change in self.changes if change.plugin == plugin]
