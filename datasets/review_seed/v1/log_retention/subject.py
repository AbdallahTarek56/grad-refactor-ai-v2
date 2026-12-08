"""Retention rules for rotated log files.

A policy removes files that are too old and then trims the remaining files,
newest first, down to a maximum count. Times are unix timestamps in whole
seconds and are always passed in by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass

SECONDS_PER_DAY = 86_400
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3_600, "d": SECONDS_PER_DAY, "w": 7 * SECONDS_PER_DAY}


@dataclass(frozen=True)
class LogFile:
    """One rotated log file."""

    name: str
    created_at: int
    size_bytes: int = 0


def parse_duration(text: str) -> int:
    """Convert a duration such as "90s", "15m", "12h", "7d" or "2w" to seconds.

    Surrounding whitespace is ignored and the unit letter is case-insensitive
    ("7D" equals "7d"). The amount must be a whole number of at least 1.
    Raises ValueError for an empty string, a missing or unknown unit, or an
    amount that is not a positive integer.
    """
    cleaned = text.strip().lower()
    if len(cleaned) < 2:
        raise ValueError(f"bad duration: {text!r}")
    amount, unit = cleaned[:-1], cleaned[-1]
    if unit not in _UNIT_SECONDS:
        raise ValueError(f"unknown unit in {text!r}")
    if not amount.isdigit() or int(amount) < 1:
        raise ValueError(f"bad amount in {text!r}")
    return int(amount) * _UNIT_SECONDS[unit]


def age_seconds(log: LogFile, now: int) -> int:
    """Return how many seconds ago the file was created (now - created_at).

    A file created exactly at `now` has age 0. Raises ValueError when the file
    was created after `now`.
    """
    if log.created_at > now:
        raise ValueError(f"{log.name} is from the future")
    return now - log.created_at


def newest_first(logs: list[LogFile]) -> list[LogFile]:
    """Return a new list sorted by created_at descending.

    Files with the same created_at are ordered by name ascending. The input
    list is not modified.
    """
    return sorted(logs, key=lambda log: (-log.created_at, log.name))


@dataclass
class RetentionPolicy:
    """Keep files no older than max_age_seconds and at most max_count of them.

    Either limit may be None to disable it. Names in `protected` are never
    deleted and do not count toward max_count.
    """

    max_age_seconds: int | None = None
    max_count: int | None = None
    protected: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if self.max_age_seconds is not None and self.max_age_seconds < 0:
            raise ValueError("max_age_seconds must be >= 0")
        if self.max_count is not None and self.max_count < 0:
            raise ValueError("max_count must be >= 0")
        self.protected = frozenset(self.protected or ())

    def is_expired(self, log: LogFile, now: int) -> bool:
        """Return True when the file is strictly older than max_age_seconds.

        A file whose age equals the limit exactly is still kept. Always False
        when there is no age limit or when the file name is protected.
        """
        if self.max_age_seconds is None or log.name in self.protected:
            return False
        return age_seconds(log, now) > self.max_age_seconds

    def plan(self, logs: list[LogFile], now: int) -> tuple[list[str], list[str]]:
        """Split the files into (keep, delete) lists of names.

        Files are walked newest first. Protected files are always kept.
        Expired files are deleted. Of the other files the first max_count are
        kept and the rest deleted. Both lists come back in newest-first order.
        Raises ValueError if two files share a name.
        """
        seen: set[str] = set()
        for log in logs:
            if log.name in seen:
                raise ValueError(f"duplicate log name {log.name}")
            seen.add(log.name)
        keep: list[str] = []
        delete: list[str] = []
        kept_count = 0
        for log in newest_first(logs):
            if log.name in self.protected:
                keep.append(log.name)
                continue
            if self.is_expired(log, now):
                delete.append(log.name)
                continue
            if self.max_count is not None and kept_count >= self.max_count:
                delete.append(log.name)
                continue
            kept_count += 1
            keep.append(log.name)
        return keep, delete

    def reclaimed_bytes(self, logs: list[LogFile], now: int) -> int:
        """Return the total size_bytes of the files plan() would delete (0 if none)."""
        _, delete = self.plan(logs, now)
        doomed = set(delete)
        total = 0
        for log in logs:
            if log.name in doomed:
                total += log.size_bytes
        return total


def policy_from_settings(settings: dict[str, str]) -> RetentionPolicy:
    """Build a policy from text settings.

    Recognised keys are "max_age" (parsed with parse_duration), "max_count"
    (a non-negative integer) and "protected" (comma-separated names; spaces
    around names and blank entries are dropped). A missing key disables that
    rule. An unknown key raises KeyError; a max_count that is not an integer
    raises ValueError.
    """
    allowed = {"max_age", "max_count", "protected"}
    for key in settings:
        if key not in allowed:
            raise KeyError(key)
    max_age = parse_duration(settings["max_age"]) if "max_age" in settings else None
    max_count = None
    if "max_count" in settings:
        try:
            max_count = int(settings["max_count"])
        except ValueError:
            raise ValueError(f"max_count is not a number: {settings['max_count']!r}") from None
    names = [part.strip() for part in settings.get("protected", "").split(",")]
    return RetentionPolicy(max_age, max_count, frozenset(name for name in names if name))


def bytes_per_day(logs: list[LogFile]) -> list[tuple[int, int]]:
    """Total size_bytes per UTC day, as (day_number, total) pairs sorted by day.

    day_number is created_at // 86400 (days since the unix epoch). Days with
    no files are omitted; an empty input returns an empty list.
    """
    totals: dict[int, int] = {}
    for log in logs:
        day = log.created_at // SECONDS_PER_DAY
        totals[day] = totals.get(day, 0) + log.size_bytes
    return sorted(totals.items())
