"""Reports for the space manager: occupancy, revenue and plan mix."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from coworking.bookings import BookingCalendar
from coworking.invoices import InvoiceBook
from coworking.members import MemberDirectory


def occupancy(calendar: BookingCalendar, codes: list[str], day: date) -> dict[str, Decimal]:
    """Share of the opening hours each resource was booked on ``day``, in percent.

    Rounded half up to one decimal place.
    """
    open_minutes = (22 - 7) * 60
    booked = dict.fromkeys(codes, 0)
    for booking in calendar.on_day(day):
        if booking.resource in booked:
            booked[booking.resource] += booking.minutes
    return {
        code: (Decimal(minutes) * 100 / open_minutes).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        for code, minutes in booked.items()
    }


def revenue_by_month(invoices: InvoiceBook) -> dict[str, Decimal]:
    """Invoiced totals, VAT included, per month of issue ("YYYY-MM"), oldest first."""
    revenue: dict[str, Decimal] = {}
    for invoice in invoices.all():
        month = f"{invoice.issued:%Y-%m}"
        revenue[month] = revenue.get(month, Decimal("0")) + invoice.totals()[3]
    return dict(sorted(revenue.items()))


def outstanding(invoices: InvoiceBook) -> Decimal:
    """Total of all unpaid invoices, VAT included."""
    return sum((i.totals()[3] for i in invoices.all() if not i.paid), Decimal("0"))


def plan_mix(members: MemberDirectory) -> dict[str, int]:
    """Number of active members on each plan."""
    return dict(Counter(m.plan_code for m in members.active()))
