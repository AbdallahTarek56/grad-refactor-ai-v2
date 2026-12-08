from datetime import date
from decimal import Decimal

import pytest

from coworking.access import PassOffice
from coworking.bookings import BookingCalendar, Resource
from coworking.invoices import InvoiceBook
from coworking.members import Member, MemberDirectory


@pytest.fixture
def calendar():
    return BookingCalendar(
        [
            Resource("D1", "desk", 1, Decimal("6.00")),
            Resource("R-OAK", "room", 6, Decimal("25.00")),
            Resource("R-ELM", "room", 10, Decimal("40.00")),
        ]
    )


@pytest.fixture
def invoices():
    return InvoiceBook()


@pytest.fixture
def members(invoices):
    directory = MemberDirectory()
    directory.join(Member("m1", "Lina Park", "lina@example.com", "flex", date(2025, 4, 16)), invoices)
    directory.join(Member("m2", "Sam Ortiz", "sam@example.com", "resident", date(2025, 4, 1)), invoices)
    return directory


@pytest.fixture
def office(members):
    return PassOffice(members)
