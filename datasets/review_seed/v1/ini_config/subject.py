"""A small INI-style configuration reader that works on a string."""

from __future__ import annotations

DEFAULT_SECTION = "default"
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


class ConfigError(ValueError):
    """A syntax problem in the configuration text, with its 1-based line number."""

    def __init__(self, line_number: int, message: str) -> None:
        super().__init__(f"line {line_number}: {message}")
        self.line_number = line_number


def _strip_inline_comment(value: str) -> str:
    for index, char in enumerate(value):
        if char in ";#" and index > 0 and value[index - 1] in " \t":
            return value[:index].rstrip()
    return value


def _split_pair(line: str, line_number: int) -> tuple[str, str]:
    positions = [p for p in (line.find("="), line.find(":")) if p != -1]
    if not positions:
        raise ConfigError(line_number, "expected key = value")
    cut = min(positions)
    key = line[:cut].strip().lower()
    if not key:
        raise ConfigError(line_number, "empty key")
    value = _strip_inline_comment(line[cut + 1 :].strip())
    return key, value


class Config:
    """Parsed settings: section name -> {key: value}, all names lower-cased.

    Keys in the [default] section act as fallbacks for every other section.
    """

    def __init__(self) -> None:
        self.data: dict[str, dict[str, str]] = {}
        self.overridden: list[tuple[str, str]] = []

    @classmethod
    def from_string(cls, text: str, strict: bool = False) -> "Config":
        """Parse INI text.

        Blank lines and lines whose first non-space character is ";" or "#"
        are ignored. "[name]" starts a section; section and key names are
        stripped and lower-cased. A key line uses the first "=" or ":" as the
        separator. An inline comment starts at ";" or "#" preceded by a space
        or tab. A key repeated in one section replaces the earlier value and
        is recorded in `overridden` as (section, key); with strict=True it
        raises ConfigError instead. A key before any section header, an empty
        section name or a line without a separator raises ConfigError.
        """
        config = cls()
        section: str | None = None
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.strip()
            if not line or line[0] in ";#":
                continue
            if line.startswith("["):
                if not line.endswith("]"):
                    raise ConfigError(number, "unclosed section header")
                section = line[1:-1].strip().lower()
                if not section:
                    raise ConfigError(number, "empty section name")
                config.data.setdefault(section, {})
                continue
            if section is None:
                raise ConfigError(number, "key outside of a section")
            key, value = _split_pair(line, number)
            values = config.data[section]
            if key in values:
                if strict:
                    raise ConfigError(number, f"duplicate key {key!r}")
                config.overridden.append((section, key))
            values[key] = value
        return config

    def sections(self) -> list[str]:
        """Return the section names in alphabetical order, without "default"."""
        return sorted(name for name in self.data if name != DEFAULT_SECTION)

    def get(self, section: str, key: str, fallback: str | None = None) -> str | None:
        """Look up a value; names are matched case-insensitively.

        Order: the section itself, then [default], then `fallback`.
        A missing section is not an error.
        """
        section, key = section.strip().lower(), key.strip().lower()
        own = self.data.get(section, {})
        if key in own:
            return own[key]
        shared = self.data.get(DEFAULT_SECTION, {})
        if key in shared:
            return shared[key]
        return fallback

    def get_int(self, section: str, key: str, fallback: int | None = None) -> int | None:
        """Return the value as an int, or `fallback` when the key is missing.

        Raises ValueError when the stored text is not an integer.
        """
        raw = self.get(section, key)
        if raw is None:
            return fallback
        try:
            return int(raw)
        except ValueError:
            raise ValueError(f"{section}.{key} is not an integer: {raw!r}") from None

    def get_bool(self, section: str, key: str, fallback: bool = False) -> bool:
        """Return 1/true/yes/on as True and 0/false/no/off as False.

        Matching is case-insensitive. A missing key returns `fallback`; any
        other text raises ValueError.
        """
        raw = self.get(section, key)
        if raw is None:
            return fallback
        word = raw.lower()
        if word in _TRUE:
            return True
        if word in _FALSE:
            return False
        raise ValueError(f"{section}.{key} is not a boolean: {raw!r}")

    def get_list(self, section: str, key: str, separator: str = ",") -> list[str]:
        """Split the value on `separator`, strip each item and drop empty items.

        A missing key returns [].
        """
        raw = self.get(section, key)
        if raw is None:
            return []
        return [item.strip() for item in raw.split(separator) if item.strip()]

    def section_dict(self, section: str) -> dict[str, str]:
        """Return the section's effective settings: [default] values overlaid by its own.

        Raises KeyError when the section does not exist.
        """
        name = section.strip().lower()
        if name not in self.data:
            raise KeyError(section)
        merged = dict(self.data.get(DEFAULT_SECTION, {}))
        merged.update(self.data[name])
        return merged
