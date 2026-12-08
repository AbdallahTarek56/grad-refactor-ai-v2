"""Desk and meeting-room bookings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal


@dataclass(frozen=True)
class Resource:
    """Something members can book: a hot desk or a meeting room."""

    code: str
    kind: str
    seats: int
    hourly_rate: Decimal


@dataclass
class Booking:
    """One booking of one resource by one member."""

    id: int
    member_id: str
    resource: str
    start: datetime
    end: datetime
    cancelled: bool = False

    @property
    def minutes(self) -> int:
        """Length of the booking in whole minutes."""
        return int((self.end - self.start).total_seconds() // 60)


def billable_hours(booking: Booking) -> int:
    """Hours charged for a booking; a started hour is charged as a full hour."""
    return -(-booking.minutes // 60)


class BookingCalendar:
    """All bookings of the space's desks and rooms."""

    def __init__(self, resources: list[Resource]) -> None:
        self._resources = {r.code: r for r in resources}
        self._bookings: list[Booking] = []
        self._next_id = 1

    def resource(self, code: str) -> Resource:
        """Return the resource with this code."""
        try:
            return self._resources[code]
        except KeyError:
            raise KeyError(f"unknown resource {code!r}") from None

    def book(self, member_id: str, resource_code: str, start: datetime, end: datetime) -> Booking:
        """Book a resource for one stretch of time within a single day.

        The booking must fall inside opening hours, 07:00 to 22:00, and must not
        clash with another live booking of the same resource.
        """
        self.resource(resource_code)
        if end <= start or start.date() != end.date():
            raise ValueError("a booking must end after it starts, on the same day")
        if start.time() < time(7, 0) or end.time() > time(22, 0):
            raise ValueError("bookings must fall inside opening hours")
        if self._clashes(resource_code, start, end):
            raise ValueError(f"{resource_code} is already booked at that time")
        booking = Booking(self._next_id, member_id, resource_code, start, end)
        self._next_id += 1
        self._bookings.append(booking)
        return booking

    def _clashes(self, resource_code: str, start: datetime, end: datetime) -> bool:
        """Return True when a live booking of the resource overlaps [start, end).

        Bookings are half-open intervals, so back-to-back bookings do not clash.
        """
        return any(
            b.resource == resource_code and not b.cancelled and b.start <= end and start <= b.end
            for b in self._bookings
        )

    def cancel(self, booking_id: int, member_id: str) -> None:
        """Cancel a booking; only the member who made it may cancel it."""
        for booking in self._bookings:
            if booking.id == booking_id:
                if booking.member_id != member_id:
                    raise PermissionError("only the member who booked can cancel")
                booking.cancelled = True
                return
        raise KeyError(f"unknown booking {booking_id}")

    def on_day(self, day: date) -> list[Booking]:
        """Live bookings on ``day``, earliest first."""
        live = [b for b in self._bookings if not b.cancelled and b.start.date() == day]
        return sorted(live, key=lambda b: (b.start, b.resource))

    def for_member(self, member_id: str) -> list[Booking]:
        """Live bookings of one member, earliest first."""
        live = [b for b in self._bookings if not b.cancelled and b.member_id == member_id]
        return sorted(live, key=lambda b: b.start)
