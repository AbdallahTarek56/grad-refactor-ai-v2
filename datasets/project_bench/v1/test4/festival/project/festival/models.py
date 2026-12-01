"""Core records of the festival programme."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Film:
    """A film selected for the festival."""

    film_id: str
    title: str
    director: str
    runtime_minutes: int
    section: str = "competition"


@dataclass(frozen=True)
class Venue:
    """A cinema room with a fixed number of seats.

    ``changeover_minutes`` is the time the venue needs after a screening ends
    (cleaning, letting the audience out) before the next one may start.
    """

    venue_id: str
    name: str
    capacity: int
    changeover_minutes: int = 15


@dataclass(frozen=True)
class Screening:
    """One showing of a film in a venue."""

    screening_id: str
    film: Film
    venue: Venue
    start: datetime

    @property
    def end(self) -> datetime:
        """When the film finishes."""
        return self.start + timedelta(minutes=self.film.runtime_minutes)

    @property
    def day(self) -> str:
        """The festival day of the screening, as YYYY-MM-DD."""
        return self.start.date().isoformat()


@dataclass(frozen=True)
class Guest:
    """Someone accredited for reserved seats.

    ``role`` is one of ``"jury"``, ``"press"`` or ``"guest"``.
    """

    guest_id: str
    name: str
    role: str
