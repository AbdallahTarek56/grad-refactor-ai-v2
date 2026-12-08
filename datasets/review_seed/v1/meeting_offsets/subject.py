"""Meeting planner for people in different UTC offsets with local working hours."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

MIN_OFFSET = -12 * 60
MAX_OFFSET = 14 * 60


def parse_offset(text: str) -> int:
    """Parse "UTC", "UTC+5", "utc-03:30" style offsets into minutes east of UTC.

    The "UTC" prefix is case-insensitive and required. Hours may be given with or
    without ":MM". The result must lie within -12:00 .. +14:00 inclusive,
    otherwise ValueError, which is also raised for any malformed text.
    """
    cleaned = text.strip().upper()
    if not cleaned.startswith("UTC"):
        raise ValueError(f"bad offset: {text!r}")
    rest = cleaned[3:]
    if not rest:
        return 0
    sign = {"+": 1, "-": -1}.get(rest[0])
    hours_text, _, minutes_text = rest[1:].partition(":")
    if sign is None or not hours_text.isdigit() or (minutes_text and not minutes_text.isdigit()):
        raise ValueError(f"bad offset: {text!r}")
    minutes = int(minutes_text or 0)
    if minutes >= 60:
        raise ValueError(f"bad offset: {text!r}")
    total = sign * (int(hours_text) * 60 + minutes)
    if not MIN_OFFSET <= total <= MAX_OFFSET:
        raise ValueError(f"offset out of range: {text!r}")
    return total


def format_offset(minutes: int) -> str:
    """Format minutes east of UTC as "UTC+05:30" / "UTC-03:00"; zero is "UTC+00:00"."""
    sign = "-" if minutes < 0 else "+"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours:02d}:{rest:02d}"


@dataclass(frozen=True)
class Participant:
    name: str
    offset: int
    work_start: time = time(9, 0)
    work_end: time = time(17, 0)
    required: bool = True


def local_time(utc: datetime, offset: int) -> datetime:
    """Return the local wall-clock time for a UTC time at the given offset in minutes."""
    return utc + timedelta(minutes=offset)


def is_available(person: Participant, utc_start: datetime, duration: int) -> bool:
    """Return True when the whole meeting fits the person's working hours on a local weekday.

    The local start must be at or after work_start and the local end at or before
    work_end on the same local date, and that date must be Monday to Friday.
    """
    start = local_time(utc_start, person.offset)
    end = start + timedelta(minutes=duration)
    if start.weekday() >= 5 or end.date() != start.date():
        return False
    return person.work_start <= start.time() and end.time() <= person.work_end


def common_slots(people: list[Participant], day: date, duration: int, step: int = 30) -> list[datetime]:
    """Return UTC start times on the UTC `day` when every required person is available.

    Candidates start at 00:00 UTC and advance by `step` minutes while they still
    start on `day`. Results are in time order. step or duration below 1 raises
    ValueError. With no required people every candidate is returned.
    """
    if step < 1 or duration < 1:
        raise ValueError("step and duration must be positive")
    required = [p for p in people if p.required]
    slots = []
    moment = datetime.combine(day, time(0, 0))
    while moment.date() == day:
        if all(is_available(p, moment, duration) for p in required):
            slots.append(moment)
        moment += timedelta(minutes=step)
    return slots


def best_slot(people: list[Participant], day: date, duration: int, step: int = 30) -> tuple[datetime, int] | None:
    """Return (UTC start, optional people available) for the common slot that suits most optional people.

    The earliest slot wins a tie. None when there is no common slot.
    """
    optional = [p for p in people if not p.required]
    best: tuple[datetime, int] | None = None
    for slot in common_slots(people, day, duration, step):
        count = sum(1 for p in optional if is_available(p, slot, duration))
        if best is None or count > best[1]:
            best = (slot, count)
    return best


def local_agenda(people: list[Participant], utc_start: datetime) -> list[str]:
    """Return "Name: Ddd HH:MM (UTC+hh:mm)" for each person at the meeting start.

    Lines are sorted by local time (earliest first), then by name.
    """
    rows = []
    for person in people:
        moment = local_time(utc_start, person.offset)
        rows.append((moment, person.name, f"{person.name}: {moment:%a %H:%M} ({format_offset(person.offset)})"))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in rows]


def overlap_minutes(a: Participant, b: Participant) -> int:
    """Return how many minutes of a working day two people share, ignoring weekends.

    Both working windows are moved to UTC; the result is never negative.
    """
    def window(p: Participant) -> tuple[int, int]:
        start = p.work_start.hour * 60 + p.work_start.minute - p.offset
        end = p.work_end.hour * 60 + p.work_end.minute - p.offset
        return start, end

    a_start, a_end = window(a)
    b_start, b_end = window(b)
    return max(0, min(a_end, b_end) - max(a_start, b_start))
