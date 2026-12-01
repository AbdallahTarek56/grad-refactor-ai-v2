"""Sleep log statistics: parse nights, then compute averages, debt and streaks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

MAX_SLEEP_HOURS = 16
NOON = time(12, 0)


@dataclass(frozen=True)
class SleepRecord:
    night: date
    bedtime: datetime
    wake: datetime
    awakenings: int = 0

    @property
    def minutes(self) -> int:
        """Return whole minutes from bedtime to wake."""
        return int((self.wake - self.bedtime).total_seconds() // 60)


def _clock(text: str) -> time:
    hours, minutes = text.strip().split(":")
    return time(int(hours), int(minutes))


def parse_record(night: date, span: str, awakenings: int = 0) -> SleepRecord:
    """Build a record from a "HH:MM-HH:MM" span for the night starting on `night`.

    A bedtime at or after 12:00 falls on `night`; a bedtime before 12:00 is taken
    as after midnight and falls on the next day. Wake is the first time on the
    clock strictly after bedtime. Raises ValueError for a malformed span, equal
    times, negative awakenings, or a sleep longer than MAX_SLEEP_HOURS.
    """
    if awakenings < 0:
        raise ValueError("awakenings cannot be negative")
    try:
        start_text, end_text = span.split("-")
        start, end = _clock(start_text), _clock(end_text)
    except ValueError:
        raise ValueError(f"bad span: {span!r}") from None
    if start == end:
        raise ValueError("bedtime and wake are equal")
    bed_day = night if start >= NOON else night + timedelta(days=1)
    bedtime = datetime.combine(bed_day, start)
    wake = datetime.combine(bed_day, end)
    if wake <= bedtime:
        wake += timedelta(days=1)
    if wake - bedtime > timedelta(hours=MAX_SLEEP_HOURS):
        raise ValueError("sleep longer than allowed")
    return SleepRecord(night, bedtime, wake, awakenings)


def average_minutes(records: list[SleepRecord]) -> int:
    """Return the mean sleep length in minutes, rounded with round(); ValueError on an empty list."""
    if not records:
        raise ValueError("no records")
    return round(sum(r.minutes for r in records) / len(records))


def sleep_debt(records: list[SleepRecord], target_hours: float = 8.0) -> int:
    """Return total minutes slept below target, summed per night.

    Each night adds max(0, target - slept); long nights do not pay back short
    ones. An empty list gives 0.
    """
    target = int(target_hours * 60)
    debt = 0
    for record in records:
        if record.minutes < target:
            debt += target - record.minutes
    return debt


def bedtime_spread(records: list[SleepRecord]) -> int:
    """Return latest minus earliest bedtime in minutes, measured from noon of each night.

    So 23:30 and 00:30 are 60 minutes apart. Fewer than 2 records give 0.
    """
    if len(records) < 2:
        return 0
    offsets = [
        int((r.bedtime - datetime.combine(r.night, NOON)).total_seconds() // 60) for r in records
    ]
    return max(offsets) - min(offsets)


def longest_streak(records: list[SleepRecord], min_hours: float = 7.0) -> int:
    """Return the longest run of consecutive nights each with at least `min_hours` of sleep.

    Nights are consecutive when their dates differ by exactly one day; the input
    order does not matter. A night exactly at min_hours counts.
    """
    good = sorted({r.night for r in records if r.minutes >= min_hours * 60})
    best = current = 0
    previous: date | None = None
    for night in good:
        if previous is not None and night - previous == timedelta(days=1):
            current += 1
        else:
            current = 1
        best = max(best, current)
        previous = night
    return best


def weekly_average(records: list[SleepRecord]) -> list[tuple[str, int]]:
    """Return ("YYYY-Www", average minutes) per ISO week of the night date, oldest week first."""
    groups: dict[tuple[int, int], list[SleepRecord]] = {}
    for record in records:
        year, week, _ = record.night.isocalendar()
        groups.setdefault((year, week), []).append(record)
    return [(f"{y}-W{w:02d}", average_minutes(groups[(y, w)])) for y, w in sorted(groups)]


def format_minutes(minutes: int) -> str:
    """Format minutes as "7h05m" (minutes always two digits); negative input raises ValueError."""
    if minutes < 0:
        raise ValueError("minutes cannot be negative")
    hours, rest = divmod(minutes, 60)
    return f"{hours}h{rest:02d}m"


class SleepJournal:
    """One record per night."""

    def __init__(self) -> None:
        self.records: dict[date, SleepRecord] = {}

    def add(self, night: date, span: str, awakenings: int = 0) -> SleepRecord:
        """Parse and store a night; a night already stored raises ValueError."""
        if night in self.records:
            raise ValueError(f"night {night} already logged")
        record = parse_record(night, span, awakenings)
        self.records[night] = record
        return record

    def restless_nights(self, min_awakenings: int = 3) -> list[date]:
        """Return nights with at least `min_awakenings` awakenings, oldest first."""
        return sorted(n for n, r in self.records.items() if r.awakenings >= min_awakenings)

    def worst_nights(self, count: int = 3) -> list[date]:
        """Return up to `count` nights with the least sleep, shortest first, ties by earlier date."""
        ranked = sorted(self.records.values(), key=lambda r: (r.minutes, r.night))
        return [r.night for r in ranked[:count]]
