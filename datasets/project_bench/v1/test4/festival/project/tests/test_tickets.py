from datetime import datetime

import pytest

from festival.models import Film, Guest, Screening, Venue
from festival.schedule import Schedule
from festival.tickets import AllocationError, TicketOffice, book_jury, quota_for

HALL = Venue("v1", "Hall", 100)
FILM = Film("f1", "Salt Road", "L. Haddad", 90)


def office_with_one_screening() -> TicketOffice:
    programme = Schedule()
    programme.add(Screening("s1", FILM, HALL, datetime(2026, 5, 12, 19)))
    return TicketOffice(programme)


def test_quotas_round_down():
    small = Screening("s9", FILM, Venue("v9", "Box", 33), datetime(2026, 5, 12, 9))
    assert quota_for(small, "jury") == 3
    assert quota_for(small, "press") == 4
    assert quota_for(small, "guest") == 6


def test_unknown_role_has_no_quota():
    with pytest.raises(AllocationError):
        quota_for(office_with_one_screening().programme.get("s1"), "sponsor")


def test_juror_gets_one_seat_whatever_is_asked():
    office = office_with_one_screening()
    ticket = office.request(Guest("j1", "Ines", "jury"), "s1", seats=4)
    assert ticket is not None and ticket.seats == 1


def test_request_beyond_quota_is_waitlisted():
    office = office_with_one_screening()
    assert office.request(Guest("p1", "Tom", "press"), "s1", seats=10) is not None
    assert office.request(Guest("p2", "Ada", "press"), "s1", seats=6) is None
    assert office.free_in_quota("s1", "press") == 5
    assert [g.guest_id for g, _ in office.waitlist["s1"]] == ["p2"]


def test_zero_seats_is_an_error():
    office = office_with_one_screening()
    with pytest.raises(AllocationError):
        office.request(Guest("g1", "Bo", "guest"), "s1", seats=0)


def test_cancel_returns_seats():
    office = office_with_one_screening()
    office.request(Guest("g1", "Bo", "guest"), "s1", seats=3)
    assert office.cancel("s1", "g1") == 3
    assert office.issued("s1") == 0


def test_book_jury_reports_waitlisted_jurors():
    office = office_with_one_screening()
    jurors = [Guest(f"j{i}", f"Juror {i}", "jury") for i in range(12)]
    waitlisted: list[str] = []
    result = book_jury(office, jurors, ["s1"], waitlisted)
    assert result is waitlisted
    assert result == ["j10@s1", "j11@s1"]
    assert office.holders("s1") == [f"j{i}" for i in range(10)]
