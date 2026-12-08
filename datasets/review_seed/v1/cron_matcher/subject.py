"""A cron-like matcher for the minute and hour fields only.

Times are whole minutes counted from some midnight (minute 0 is 00:00 of
day 0, minute 1440 is 00:00 of day 1). The caller supplies them.
"""

from __future__ import annotations

from dataclasses import dataclass

MINUTES_PER_DAY = 1440


def _int_in_range(text: str, low: int, high: int) -> int:
    if not text.isdigit():
        raise ValueError(f"not a number: {text!r}")
    value = int(text)
    if value < low or value > high:
        raise ValueError(f"{value} is outside {low}-{high}")
    return value


def parse_field(text: str, low: int, high: int) -> frozenset[int]:
    """Expand one cron field into the set of values it allows.

    Comma-separated parts, each one of: "*" (every value), "N", "A-B"
    (inclusive), and any of those followed by "/S" to take every S-th value
    starting at the range start. Values must lie in low..high inclusive,
    A must not exceed B and S must be at least 1. Raises ValueError otherwise,
    including for an empty field or empty part.
    """
    values: set[int] = set()
    if not text.strip():
        raise ValueError("empty field")
    for part in text.split(","):
        part = part.strip()
        if not part:
            raise ValueError("empty part in field")
        base, slash, step_text = part.partition("/")
        step = 1
        if slash:
            step = _int_in_range(step_text, 1, high - low + 1)
        if base == "*":
            start, stop = low, high
        elif "-" in base:
            first, _, last = base.partition("-")
            start, stop = _int_in_range(first, low, high), _int_in_range(last, low, high)
            if start > stop:
                raise ValueError(f"range {base} runs backwards")
        else:
            start = _int_in_range(base, low, high)
            stop = high if slash else start
        values.update(range(start, stop + 1, step))
    return frozenset(values)


def compress(values: frozenset[int] | set[int] | list[int]) -> str:
    """Write a set of numbers compactly: sorted, runs of consecutive values as "A-B".

    A run needs at least two values to become a range ({4, 5} -> "4-5").
    Parts are joined with ",". An empty input gives "".
    """
    ordered = sorted(set(values))
    parts: list[str] = []
    index = 0
    while index < len(ordered):
        end = index
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
            end += 1
        if end > index:
            parts.append(f"{ordered[index]}-{ordered[end]}")
        else:
            parts.append(str(ordered[index]))
        index = end + 1
    return ",".join(parts)


def to_clock(total_minutes: int) -> str:
    """Format a minute count as "HH:MM" within its day (zero-padded, 24-hour).

    Raises ValueError for a negative count.
    """
    if total_minutes < 0:
        raise ValueError("minutes must not be negative")
    hour, minute = divmod(total_minutes % MINUTES_PER_DAY, 60)
    return f"{hour:02d}:{minute:02d}"


@dataclass(frozen=True)
class CronSpec:
    """Allowed minutes (0-59) and hours (0-23)."""

    minutes: frozenset[int]
    hours: frozenset[int]

    @classmethod
    def parse(cls, expression: str) -> "CronSpec":
        """Parse "MINUTE HOUR", for example "*/15 9-17" or "0,30 8".

        The two fields are separated by any whitespace. Raises ValueError
        when there are not exactly two fields or a field is invalid.
        """
        fields = expression.split()
        if len(fields) != 2:
            raise ValueError("expected two fields: minute and hour")
        return cls(parse_field(fields[0], 0, 59), parse_field(fields[1], 0, 23))

    def matches(self, total_minutes: int) -> bool:
        """Return True when the minute and hour of `total_minutes` are both allowed."""
        hour, minute = divmod(total_minutes % MINUTES_PER_DAY, 60)
        return minute in self.minutes and hour in self.hours

    def next_run(self, after: int) -> int:
        """Return the first matching minute strictly after `after`.

        A spec always matches at least once a day, so the search covers at
        most 1440 minutes.
        """
        for candidate in range(after + 1, after + 1 + MINUTES_PER_DAY):
            if self.matches(candidate):
                return candidate
        raise RuntimeError("spec never matches")  # unreachable for parsed specs

    def runs_between(self, start: int, end: int) -> list[int]:
        """Return the matching minutes in the half-open range [start, end), ascending.

        An empty or reversed range gives []. Raises ValueError when the
        range is longer than 7 days (10080 minutes).
        """
        if end - start > 7 * MINUTES_PER_DAY:
            raise ValueError("range longer than a week")
        return [m for m in range(start, end) if self.matches(m)]

    def runs_per_day(self) -> int:
        """Return how many times a day the spec fires (minutes x hours)."""
        return len(self.minutes) * len(self.hours)

    def describe(self) -> str:
        """Return "minutes <list> past hours <list>" using compress() for each list."""
        return f"minutes {compress(self.minutes)} past hours {compress(self.hours)}"
