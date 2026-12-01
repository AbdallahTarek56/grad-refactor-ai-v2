"""Staff for events: how many people, for how long, and who."""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from catering.events import Event

GUESTS_PER_SERVER = 20
GUESTS_PER_CHEF = 40
SETUP = timedelta(hours=2)
BREAKDOWN = timedelta(hours=1)
MAX_WEEKLY_HOURS = 48.0


@dataclass(frozen=True)
class Shift:
    """One person working one event."""

    staff: str
    role: str
    day: date
    start: time
    end: time

    @property
    def hours(self) -> float:
        """Length of the shift in hours."""
        return shift_hours(self.start, self.end)


def shift_hours(start: time, end: time) -> float:
    """Length of a shift in hours.

    A shift whose end is earlier than its start finishes after midnight.
    """
    begin = start.hour * 60 + start.minute
    finish = end.hour * 60 + end.minute
    if finish < begin:
        finish += 24 * 60
    return (finish - begin) / 60


def servers_needed(guests: int) -> int:
    """Waiting staff for an event: one server per started group of 20 guests."""
    return math.ceil(guests / GUESTS_PER_SERVER)


def chefs_needed(guests: int) -> int:
    """Chefs for an event: one per started group of 40 guests."""
    return math.ceil(guests / GUESTS_PER_CHEF)


def event_shift_times(event: Event) -> tuple[time, time]:
    """Staff arrive two hours before the event and leave an hour after it ends."""
    arrive = datetime.combine(event.day, event.start) - SETUP
    leave = datetime.combine(event.day, event.end) + BREAKDOWN
    return arrive.time(), leave.time()


def build_rota(event: Event, servers: list[str], chefs: list[str], seed: int) -> list[Shift]:
    """Choose who works the event.

    Staff are drawn in a shuffled order so the work is spread around; the
    shuffle is seeded, so the same seed always gives the same rota.
    """
    rng = random.Random(seed)
    start, end = event_shift_times(event)
    rota = []
    for role, pool, needed in (
        ("server", servers, servers_needed(event.guest_count)),
        ("chef", chefs, chefs_needed(event.guest_count)),
    ):
        if len(pool) < needed:
            raise ValueError(f"{event.event_id} needs {needed} {role}s, {len(pool)} available")
        order = list(pool)
        rng.shuffle(order)
        rota.extend(Shift(name, role, event.day, start, end) for name in order[:needed])
    return rota


def weekly_hours(shifts: Iterable[Shift]) -> dict[str, float]:
    """Hours worked by each person over the given shifts."""
    totals: dict[str, float] = {}
    for shift in shifts:
        totals[shift.staff] = totals.get(shift.staff, 0.0) + shift.hours
    return totals


def over_limit(shifts: Iterable[Shift]) -> list[str]:
    """People who would work more than the weekly maximum, sorted."""
    return sorted(name for name, hours in weekly_hours(shifts).items() if hours > MAX_WEEKLY_HOURS)
