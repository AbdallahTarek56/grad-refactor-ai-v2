"""Travel-lift bookings: hauling boats out in autumn and launching them in spring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from boatyard import storage
from boatyard.models import Boat

LIFT_CAPACITY_T = 35.0
MAX_LIFTS_PER_DAY = 6
KINDS = ("haul", "launch")


class SchedulingError(Exception):
    """Raised when a lift booking cannot be made."""


@dataclass(frozen=True)
class Booking:
    """One lift movement of one boat on one day."""

    boat_id: str
    day: date
    kind: str


class HaulOutSchedule:
    """Bookings for the yard's single travel lift.

    The lift works Monday to Saturday and can move at most ``max_per_day``
    boats a day.
    """

    def __init__(
        self,
        lift_capacity_t: float = LIFT_CAPACITY_T,
        max_per_day: int = MAX_LIFTS_PER_DAY,
    ) -> None:
        self.lift_capacity_t = lift_capacity_t
        self.max_per_day = max_per_day
        self._bookings: dict[date, list[Booking]] = {}

    def bookings_on(self, day: date) -> list[Booking]:
        """Return the bookings for a day, in the order they were made."""
        return list(self._bookings.get(day, []))

    def has_room(self, day: date) -> bool:
        """True when the lift works on ``day`` and is not fully booked."""
        if day.weekday() == 6:
            return False
        return len(self._bookings.get(day, [])) < self.max_per_day

    def book(self, boat: Boat, day: date, kind: str) -> Booking:
        """Book the lift for a boat on a day; ``kind`` is "haul" or "launch"."""
        if kind not in KINDS:
            raise SchedulingError(f"unknown lift movement {kind!r}")
        if boat.weight_t > self.lift_capacity_t:
            raise SchedulingError(f"{boat.boat_id} is too heavy for the lift")
        if not self.has_room(day):
            raise SchedulingError(f"no lift slot left on {day.isoformat()}")
        if any(b.boat_id == boat.boat_id for b in self._bookings.get(day, [])):
            raise SchedulingError(f"{boat.boat_id} is already booked on {day.isoformat()}")
        booking = Booking(boat.boat_id, day, kind)
        self._bookings.setdefault(day, []).append(booking)
        return booking

    def cancel(self, boat_id: str, day: date) -> None:
        """Remove the boat's booking on ``day``."""
        bookings = self._bookings.get(day, [])
        remaining = [b for b in bookings if b.boat_id != boat_id]
        if len(remaining) == len(bookings):
            raise SchedulingError(f"{boat_id} has no booking on {day.isoformat()}")
        self._bookings[day] = remaining

    def launched_by(self, day: date) -> set[str]:
        """Ids of the boats with a launch booked on or before ``day``."""
        return {
            booking.boat_id
            for booked_day, bookings in self._bookings.items()
            if booked_day <= day
            for booking in bookings
            if booking.kind == "launch"
        }


def plan_spring_launch(
    schedule: HaulOutSchedule,
    yard: storage.StorageYard,
    boats: list[Boat],
    first_day: date,
    last_day: date,
) -> list[Booking]:
    """Book a launch for every stored boat between ``first_day`` and ``last_day``.

    Boats go back in the water in berth order, so the rows nearest the slipway
    empty first, and each boat takes the earliest day with room on the lift.
    """
    planned: list[Booking] = []
    day = first_day
    for boat in sorted(boats, key=lambda b: yard.berth_of(b.boat_id) or ""):
        booked = False
        while not booked and day <= last_day:
            if schedule.has_room(day):
                if boat.weight_t <= schedule.lift_capacity_t:
                    if yard.berth_of(boat.boat_id) is not None:
                        planned.append(schedule.book(boat, day, "launch"))
                        booked = True
                    else:
                        raise SchedulingError(f"{boat.boat_id} is not in storage")
                else:
                    raise SchedulingError(f"{boat.boat_id} is too heavy for the lift")
            if not booked:
                day += timedelta(days=1)
        if not booked:
            raise SchedulingError(f"no lift day left for {boat.boat_id}")
    return planned
