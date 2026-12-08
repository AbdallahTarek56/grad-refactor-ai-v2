import random
from datetime import date, datetime
from decimal import Decimal

import pytest

from coworking.access import CODE_ALPHABET, CODE_LENGTH, PassOffice
from coworking.bookings import Booking, BookingCalendar, Resource, billable_hours
from coworking.invoices import InvoiceBook, InvoiceLine
from coworking.members import Member, MemberDirectory
from coworking.plans import PLANS, HourCredits


def _calendar():
    return BookingCalendar([Resource("R-1", "room", 8, Decimal("30.00"))])


def _office():
    invoices = InvoiceBook()
    members = MemberDirectory()
    members.join(Member("m1", "Ada Moss", "ada@example.com", "flex", date(2025, 3, 1)), invoices)
    return PassOffice(members)


def test_B1_back_to_back_bookings_are_allowed():
    calendar = _calendar()
    calendar.book("m1", "R-1", datetime(2025, 5, 12, 9), datetime(2025, 5, 12, 11))
    calendar.book("m2", "R-1", datetime(2025, 5, 12, 11), datetime(2025, 5, 12, 12))
    calendar.book("m3", "R-1", datetime(2025, 5, 12, 8), datetime(2025, 5, 12, 9))
    assert len(calendar.on_day(date(2025, 5, 12))) == 3


def test_B2_vat_is_charged_on_the_discounted_amount():
    invoice = InvoiceBook().create(
        "m1", date(2025, 6, 1), [InvoiceLine("Team plan", Decimal("100.00"))], Decimal("0.10")
    )
    assert invoice.totals() == (
        Decimal("100.00"),
        Decimal("10.00"),
        Decimal("18.00"),
        Decimal("108.00"),
    )


def test_B3_room_hours_renew_each_month():
    credits = HourCredits()
    credits.enrol("m1", PLANS["flex"])
    assert credits.use("m1", date(2025, 1, 20), 2) == 0
    assert credits.remaining("m1", date(2025, 1, 21)) == 0
    assert credits.remaining("m1", date(2025, 2, 3)) == 2
    assert credits.use("m1", date(2025, 2, 3), 2) == 0


def test_S1_pass_codes_do_not_follow_the_random_seed():
    office = _office()
    random.seed(1234)
    first = office.issue("m1", date(2025, 5, 1), date(2025, 5, 31)).code
    random.seed(1234)
    second = office.issue("m1", date(2025, 5, 1), date(2025, 5, 31)).code
    assert first != second


def test_keep_pass_code_shape():
    office = _office()
    code = office.issue("m1", date(2025, 5, 1), date(2025, 5, 31)).code
    assert len(code) == CODE_LENGTH
    assert set(code) <= set(CODE_ALPHABET)
    assert office.admits(code, datetime(2025, 5, 2, 8, 0))


def test_keep_overlapping_bookings_rejected():
    calendar = _calendar()
    calendar.book("m1", "R-1", datetime(2025, 5, 12, 9), datetime(2025, 5, 12, 11))
    with pytest.raises(ValueError):
        calendar.book("m2", "R-1", datetime(2025, 5, 12, 10, 59), datetime(2025, 5, 12, 12))
    with pytest.raises(ValueError):
        calendar.book("m2", "R-1", datetime(2025, 5, 12, 8), datetime(2025, 5, 12, 9, 1))
    with pytest.raises(ValueError):
        calendar.book("m2", "R-1", datetime(2025, 5, 12, 9, 30), datetime(2025, 5, 12, 10))


def test_keep_started_hours_are_billed_in_full():
    def booking(minutes):
        start = datetime(2025, 5, 12, 9)
        end = datetime(2025, 5, 12, 9 + minutes // 60, minutes % 60)
        return Booking(1, "m1", "R-1", start, end)

    assert billable_hours(booking(60)) == 1
    assert billable_hours(booking(61)) == 2
    assert billable_hours(booking(1)) == 1
    assert billable_hours(booking(120)) == 2


def test_keep_failed_export_leaves_nothing_behind(tmp_path):
    book = InvoiceBook()
    book.create("m1", date(2025, 6, 1), [InvoiceLine("Day pass", Decimal("20"))])
    target = tmp_path / "missing" / "invoices.csv"
    with pytest.raises(OSError):
        book.export_csv(target)
    assert not target.exists()
    assert not (tmp_path / "missing").exists()


def test_keep_export_writes_every_invoice(tmp_path):
    book = InvoiceBook()
    book.create("m1", date(2025, 6, 1), [InvoiceLine("Day pass", Decimal("20"))])
    book.create("m2", date(2025, 6, 2), [InvoiceLine("Day pass", Decimal("20"))])
    target = tmp_path / "invoices.csv"
    assert book.export_csv(target) == 2
    assert len(target.read_text(encoding="utf-8").splitlines()) == 3


def test_keep_totals_without_discount():
    invoice = InvoiceBook().create("m1", date(2025, 6, 1), [InvoiceLine("Desk", Decimal("40.00"))])
    assert invoice.totals()[2:] == (Decimal("8.00"), Decimal("48.00"))


def test_keep_extra_hours_reset_with_the_month():
    credits = HourCredits()
    credits.enrol("m1", PLANS["flex"])
    assert credits.use("m1", date(2025, 1, 20), 5) == 3
    assert credits.extra_hours("m1") == 3
    credits.remaining("m1", date(2025, 2, 1))
    assert credits.extra_hours("m1") == 0
