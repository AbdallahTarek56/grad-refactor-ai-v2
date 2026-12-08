"""Train timetable: which trains leave a station on a day, and the next one from now."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

DAY_CODES = ("mo", "tu", "we", "th", "fr", "sa", "su")


def parse_days(spec: str) -> frozenset[int]:
    """Turn a day spec into weekday numbers (Monday is 0).

    Accepts "daily", single codes ("Sa"), ranges ("Mo-Fr") and comma lists of
    both ("Mo-We,Sa"). Codes are case-insensitive. A range whose end comes before
    its start wraps over the weekend ("Fr-Mo" is Fr, Sa, Su, Mo). Unknown codes
    or an empty spec raise ValueError.
    """
    text = spec.strip().lower()
    if text == "daily":
        return frozenset(range(7))
    days: set[int] = set()
    for part in text.split(","):
        first, _, last = part.strip().partition("-")
        if first not in DAY_CODES or (last and last not in DAY_CODES):
            raise ValueError(f"bad day spec: {spec!r}")
        start = DAY_CODES.index(first)
        end = DAY_CODES.index(last) if last else start
        span = (end - start) % 7
        days.update((start + step) % 7 for step in range(span + 1))
    return frozenset(days)


@dataclass(frozen=True)
class Departure:
    train: str
    station: str
    leaves: time
    destination: str
    days: frozenset[int]
    platform: str = "1"


def minutes_until(now: datetime, then: datetime) -> int:
    """Return whole minutes from now until then, rounding up partial minutes; ValueError if then is before now."""
    seconds = (then - now).total_seconds()
    if seconds < 0:
        raise ValueError("time is in the past")
    return math.ceil(seconds / 60)


def format_countdown(minutes: int) -> str:
    """Format a countdown: "now" for 0, "N min" below 60, "H h MM min" from 60 on; negative raises ValueError."""
    if minutes < 0:
        raise ValueError("negative countdown")
    if minutes == 0:
        return "now"
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest:02d} min"


class Timetable:
    """Departures per station with optional per-train delays in minutes."""

    def __init__(self) -> None:
        self.departures: list[Departure] = []
        self.delays: dict[str, int] = {}

    def add(self, departure: Departure) -> None:
        """Add a departure; the same train at the same station (case-insensitive) twice raises ValueError."""
        for existing in self.departures:
            if existing.train == departure.train and existing.station.lower() == departure.station.lower():
                raise ValueError(f"{departure.train} already stops at {departure.station}")
        self.departures.append(departure)

    def set_delay(self, train: str, minutes: int) -> None:
        """Record a delay for a train; 0 removes it and negative minutes raise ValueError."""
        if minutes < 0:
            raise ValueError("delay cannot be negative")
        if minutes == 0:
            self.delays.pop(train, None)
        else:
            self.delays[train] = minutes

    def departures_on(self, station: str, day: date) -> list[Departure]:
        """Return the station's departures running on `day`, by scheduled time then train id.

        The station name is matched case-insensitively.
        """
        wanted = station.lower()
        running = [
            d for d in self.departures if d.station.lower() == wanted and day.weekday() in d.days
        ]
        return sorted(running, key=lambda d: (d.leaves, d.train))

    def expected_time(self, departure: Departure, day: date) -> datetime:
        """Return the scheduled datetime on `day` plus the train's delay, if any."""
        scheduled = datetime.combine(day, departure.leaves)
        return scheduled + timedelta(minutes=self.delays.get(departure.train, 0))

    def next_departure(
        self,
        station: str,
        now: datetime,
        destination: str | None = None,
        min_minutes: int = 0,
    ) -> tuple[datetime, Departure] | None:
        """Return (expected time, departure) of the first train you can still catch.

        A train counts when its expected time is at or after now + min_minutes.
        Today and the next seven days are searched; delays move trains later. With
        a destination only trains to it (case-insensitive) count. None if nothing.
        """
        earliest = now + timedelta(minutes=min_minutes)
        best: tuple[datetime, Departure] | None = None
        for offset in range(8):
            day = now.date() + timedelta(days=offset)
            for dep in self.departures_on(station, day):
                if destination is not None and dep.destination.lower() != destination.lower():
                    continue
                expected = self.expected_time(dep, day)
                if expected >= earliest and (best is None or expected < best[0]):
                    best = (expected, dep)
            if best is not None:
                return best
        return None

    def board(self, station: str, now: datetime, count: int = 3) -> list[str]:
        """Return up to `count` lines "HH:MM TRAIN DESTINATION (+N)" for today's trains not yet gone.

        A train is listed while its expected time is at or after now. "(+N)" is
        added only for delayed trains. Lines are ordered by expected time.
        """
        today = now.date()
        rows = []
        for dep in self.departures_on(station, today):
            expected = self.expected_time(dep, today)
            if expected >= now:
                rows.append((expected, dep))
        rows.sort(key=lambda row: (row[0], row[1].train))
        lines = []
        for expected, dep in rows[:count]:
            line = f"{dep.leaves:%H:%M} {dep.train} {dep.destination}"
            if dep.train in self.delays:
                line += f" (+{self.delays[dep.train]})"
            lines.append(line)
        return lines
