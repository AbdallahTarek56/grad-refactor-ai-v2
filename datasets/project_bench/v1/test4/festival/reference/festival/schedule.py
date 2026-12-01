"""The festival schedule: which film plays in which venue, and when."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

from festival import tickets
from festival.models import Screening


class ScheduleConflict(ValueError):
    """Raised when a screening cannot be placed in the schedule."""


class Schedule:
    """All screenings of the festival, indexed by screening id."""

    def __init__(self) -> None:
        self._screenings: dict[str, Screening] = {}

    def __len__(self) -> int:
        return len(self._screenings)

    def __iter__(self) -> Iterator[Screening]:
        return iter(sorted(self._screenings.values(), key=lambda s: s.start))

    def add(self, screening: Screening) -> None:
        """Place a screening in the schedule.

        A venue is busy from the start of a screening until its end plus the
        venue's changeover time. A screening is refused when its venue is busy
        at any moment it needs the venue, counting its own changeover, whether
        the screening already booked is earlier or later in the day. Starting
        exactly when a changeover finishes is allowed.
        """
        if screening.screening_id in self._screenings:
            raise ScheduleConflict(f"screening {screening.screening_id} already exists")
        for other in self._screenings.values():
            if other.venue.venue_id != screening.venue.venue_id:
                continue
            busy_until = other.end + timedelta(minutes=other.venue.changeover_minutes)
            needs_until = screening.end + timedelta(minutes=screening.venue.changeover_minutes)
            if screening.start < busy_until and other.start < needs_until:
                raise ScheduleConflict(
                    f"{screening.film.title} clashes with {other.film.title} "
                    f"in {other.venue.name}"
                )
        self._screenings[screening.screening_id] = screening

    def remove(self, screening_id: str) -> Screening:
        """Take a screening out of the schedule and return it."""
        try:
            return self._screenings.pop(screening_id)
        except KeyError:
            raise KeyError(f"unknown screening {screening_id}") from None

    def get(self, screening_id: str) -> Screening:
        """The screening with this id; KeyError when there is none."""
        return self._screenings[screening_id]

    def days(self) -> list[str]:
        """Every day with at least one screening, in order."""
        return sorted({s.day for s in self._screenings.values()})

    def for_day(self, day: str) -> list[Screening]:
        """Screenings on a day (YYYY-MM-DD), earliest first."""
        return [s for s in self if s.day == day]

    def for_film(self, film_id: str) -> list[Screening]:
        """Every screening of one film, earliest first."""
        return [s for s in self if s.film.film_id == film_id]

    def day_listing(self, day: str, office: tickets.TicketOffice) -> list[str]:
        """One printable line per screening of the day, with the public seats."""
        lines = []
        for screening in self.for_day(day):
            seats = office.public_seats(screening.screening_id)
            lines.append(
                f"{screening.start:%H:%M}  {screening.venue.name:<14} "
                f"{screening.film.title} ({seats} seats)"
            )
        return lines
