from datetime import date, datetime

import pytest

from coworking.bookings import billable_hours


def at(hour, minute=0, day=12):
    return datetime(2025, 5, day, hour, minute)


def test_overlapping_booking_rejected(calendar):
    calendar.book("m1", "R-OAK", at(9), at(11))
    with pytest.raises(ValueError):
        calendar.book("m2", "R-OAK", at(10), at(12))
    calendar.book("m2", "R-ELM", at(10), at(12))


def test_outside_opening_hours_rejected(calendar):
    with pytest.raises(ValueError):
        calendar.book("m1", "D1", at(6, 30), at(8))
    with pytest.raises(ValueError):
        calendar.book("m1", "D1", at(21), at(22, 30))


def test_cancel_frees_the_slot(calendar):
    booking = calendar.book("m1", "R-OAK", at(14), at(15))
    with pytest.raises(PermissionError):
        calendar.cancel(booking.id, "m2")
    calendar.cancel(booking.id, "m1")
    calendar.book("m2", "R-OAK", at(14), at(15))
    assert [b.member_id for b in calendar.on_day(date(2025, 5, 12))] == ["m2"]


def test_billable_hours(calendar):
    booking = calendar.book("m1", "D1", at(9), at(10, 30))
    assert billable_hours(booking) == 2
    assert calendar.for_member("m1") == [booking]
