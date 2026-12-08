from datetime import datetime

import pytest

from festival.models import Film, Screening, Venue
from festival.schedule import Schedule, ScheduleConflict
from festival.tickets import TicketOffice

GRAND = Venue("v1", "Grand Hall", 200, changeover_minutes=20)
STUDIO = Venue("v2", "Studio 2", 60)
DUNES = Film("f1", "Dunes", "A. Karim", 110)
HARBOUR = Film("f2", "Harbour Lights", "M. Osei", 95)


def at(hour: int, minute: int = 0, day: int = 12) -> datetime:
    return datetime(2026, 5, day, hour, minute)


def test_screenings_in_different_venues_may_overlap():
    programme = Schedule()
    programme.add(Screening("s1", DUNES, GRAND, at(18)))
    programme.add(Screening("s2", HARBOUR, STUDIO, at(18)))
    assert len(programme) == 2


def test_screening_starting_during_another_is_refused():
    programme = Schedule()
    programme.add(Screening("s1", DUNES, GRAND, at(18)))
    with pytest.raises(ScheduleConflict):
        programme.add(Screening("s2", HARBOUR, GRAND, at(19, 30)))


def test_screening_starting_during_changeover_is_refused():
    programme = Schedule()
    programme.add(Screening("s1", DUNES, GRAND, at(18)))
    with pytest.raises(ScheduleConflict):
        programme.add(Screening("s2", HARBOUR, GRAND, at(20, 0)))


def test_duplicate_id_is_refused():
    programme = Schedule()
    programme.add(Screening("s1", DUNES, GRAND, at(10)))
    with pytest.raises(ScheduleConflict):
        programme.add(Screening("s1", HARBOUR, STUDIO, at(15)))


def test_for_day_is_in_time_order():
    programme = Schedule()
    programme.add(Screening("late", DUNES, GRAND, at(21)))
    programme.add(Screening("early", HARBOUR, STUDIO, at(11)))
    programme.add(Screening("other_day", HARBOUR, STUDIO, at(11, day=13)))
    assert [s.screening_id for s in programme.for_day("2026-05-12")] == ["early", "late"]
    assert programme.days() == ["2026-05-12", "2026-05-13"]


def test_remove_and_for_film():
    programme = Schedule()
    programme.add(Screening("s1", DUNES, GRAND, at(10)))
    programme.add(Screening("s2", DUNES, STUDIO, at(16)))
    assert programme.remove("s1").screening_id == "s1"
    assert [s.screening_id for s in programme.for_film("f1")] == ["s2"]
    with pytest.raises(KeyError):
        programme.remove("s1")


def test_day_listing_shows_public_seats():
    programme = Schedule()
    programme.add(Screening("s1", HARBOUR, STUDIO, at(14, 30)))
    office = TicketOffice(programme)
    lines = programme.day_listing("2026-05-12", office)
    assert lines == ["14:30  Studio 2       Harbour Lights (33 seats)"]
