"""Weekly thermostat schedule: setpoint periods per weekday and lookups."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MIN_SETPOINT_C = 5.0
MAX_SETPOINT_C = 30.0
DEFAULT_SETPOINT_C = 16.0


@dataclass(frozen=True)
class Period:
    start: time
    setpoint_c: float


def parse_day(name: str) -> int:
    """Return the weekday index for a day name, 0 for Monday up to 6 for Sunday.

    The name is case-insensitive and surrounding whitespace is ignored. Either the
    full name ("Tuesday") or its first three letters ("tue") is accepted. Anything
    else raises ValueError.
    """
    cleaned = name.strip().lower()
    for index, full in enumerate(DAY_NAMES):
        if cleaned == full or cleaned == full[:3]:
            return index
    raise ValueError(f"unknown day: {name!r}")


def parse_hhmm(text: str) -> time:
    """Parse a 24-hour "HH:MM" string into a time.

    Hours must be 0 to 23 and minutes 0 to 59, both inclusive. A missing colon,
    non-numeric parts or out-of-range values raise ValueError.
    """
    hours_text, sep, minutes_text = text.strip().partition(":")
    if not sep:
        raise ValueError(f"missing ':' in {text!r}")
    try:
        hours, minutes = int(hours_text), int(minutes_text)
    except ValueError:
        raise ValueError(f"not a time: {text!r}") from None
    if not 0 <= hours <= 23 or not 0 <= minutes <= 59:
        raise ValueError(f"time out of range: {text!r}")
    return time(hours, minutes)


def clamp_setpoint(value: float, low: float = MIN_SETPOINT_C, high: float = MAX_SETPOINT_C) -> float:
    """Clamp a setpoint into [low, high] (both inclusive) and round it to 0.5 degrees.

    Rounding is half-up: 20.25 becomes 20.5 and 20.24 becomes 20.0. Clamping is
    applied before rounding. Raises ValueError when low is greater than high.
    """
    if low > high:
        raise ValueError("low must not exceed high")
    bounded = min(max(value, low), high)
    return math.floor(bounded * 2 + 0.5) / 2


def _minutes(moment: time) -> int:
    return moment.hour * 60 + moment.minute


class WeeklySchedule:
    """Setpoint periods for each weekday; a period lasts until the next one starts."""

    def __init__(self, default_setpoint_c: float = DEFAULT_SETPOINT_C) -> None:
        self.default_setpoint_c = default_setpoint_c
        self._days: dict[int, list[Period]] = {}

    def periods(self, day: str) -> list[Period]:
        """Return a copy of the periods for a day, sorted by start time (empty if none)."""
        return list(self._days.get(parse_day(day), []))

    def set_period(self, day: str, start: str, setpoint_c: float) -> Period:
        """Add a period on a day starting at "HH:MM" and return it.

        The setpoint goes through clamp_setpoint. A period with the same start on
        the same day is replaced. Periods stay sorted by start time.
        """
        index = parse_day(day)
        period = Period(parse_hhmm(start), clamp_setpoint(setpoint_c))
        kept = [p for p in self._days.get(index, []) if p.start != period.start]
        kept.append(period)
        kept.sort(key=lambda p: p.start)
        self._days[index] = kept
        return period

    def remove_period(self, day: str, start: str) -> bool:
        """Remove the period starting at "HH:MM" on a day; return True if one was removed."""
        index = parse_day(day)
        wanted = parse_hhmm(start)
        before = self._days.get(index, [])
        after = [p for p in before if p.start != wanted]
        if len(after) == len(before):
            return False
        self._days[index] = after
        return True

    def copy_day(self, source: str, targets: list[str] | None = None) -> int:
        """Copy the periods of `source` onto each target day, replacing what they had.

        With targets None every other day of the week is a target. The source day
        itself is skipped if listed. Returns the number of target days written.
        """
        src = parse_day(source)
        indexes = range(7) if targets is None else [parse_day(t) for t in targets]
        written = 0
        for index in indexes:
            if index == src:
                continue
            self._days[index] = list(self._days.get(src, []))
            written += 1
        return written

    def _carry_in(self, weekday: int) -> float:
        for back in range(1, 8):
            periods = self._days.get((weekday - back) % 7)
            if periods:
                return periods[-1].setpoint_c
        return self.default_setpoint_c

    def setpoint_at(self, moment: datetime) -> float:
        """Return the setpoint in effect at `moment`.

        That is the last period of the same weekday whose start is at or before the
        moment's time. Before the day's first period the last period of the closest
        earlier day with periods carries over (wrapping round the week). With no
        periods at all the default setpoint is returned.
        """
        now = moment.time()
        today = [p for p in self._days.get(moment.weekday(), []) if p.start <= now]
        if today:
            return today[-1].setpoint_c
        return self._carry_in(moment.weekday())

    def next_change(self, moment: datetime) -> datetime | None:
        """Return the first period start strictly after `moment`, or None if the schedule is empty.

        The search covers the rest of today and the following seven days.
        """
        for offset in range(8):
            day = moment.date() + timedelta(days=offset)
            for period in self._days.get(day.weekday(), []):
                candidate = datetime.combine(day, period.start)
                if candidate > moment:
                    return candidate
        return None

    def heating_degree_hours(self, day: str, outside_c: float) -> float:
        """Return sum of max(0, setpoint - outside) times hours over a whole day.

        The day runs from 00:00 to 24:00, starting with the carried-in setpoint.
        The result is rounded to 2 decimals.
        """
        index = parse_day(day)
        bounds = [(0, self._carry_in(index))]
        bounds += [(_minutes(p.start), p.setpoint_c) for p in self._days.get(index, [])]
        total = 0.0
        for position, (start, setpoint) in enumerate(bounds):
            end = bounds[position + 1][0] if position + 1 < len(bounds) else 24 * 60
            gap = setpoint - outside_c
            if gap > 0:
                total += gap * (end - start) / 60
        return round(total, 2)


def week_start(on: date) -> date:
    """Return the Monday on or before `on` (the same date when `on` is a Monday)."""
    return on - timedelta(days=on.weekday())
