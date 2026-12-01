"""Quotes for clients: food, staff and the service charge."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from catering.events import Event
from catering.staffing import chefs_needed, event_shift_times, shift_hours

SERVER_RATE = Decimal("17.50")
CHEF_RATE = Decimal("24.00")
SERVICE_CHARGE = Decimal("0.10")
DEPOSIT_SHARE = Decimal("0.30")
LARGE_EVENT_GUESTS = 100
LARGE_EVENT_DISCOUNT = Decimal("0.08")


def money(amount: Decimal) -> Decimal:
    """Round to whole pence."""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class QuoteLine:
    """One priced line of a quote."""

    description: str
    amount: Decimal


@dataclass
class Quote:
    """A priced offer for one event."""

    event_id: str
    lines: list[QuoteLine] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        """Everything the client pays."""
        return sum((line.amount for line in self.lines), Decimal("0"))


def chargeable_guests(event: Event) -> int:
    """Clients pay for at least the menu's minimum number of guests."""
    return max(event.guest_count, event.menu.minimum_guests)


def food_line(event: Event) -> QuoteLine:
    """Food at the menu price per head.

    Events charged for LARGE_EVENT_GUESTS guests or more get the large-event
    discount on food.
    """
    guests = chargeable_guests(event)
    amount = event.menu.price_per_head() * guests
    if guests >= LARGE_EVENT_GUESTS:
        amount -= amount * LARGE_EVENT_DISCOUNT
    return QuoteLine(f"{event.menu.name} menu for {guests} guests", money(amount))


def staff_line(event: Event) -> QuoteLine:
    """Servers and chefs for the whole shift, set-up and clearing included."""
    start, end = event_shift_times(event)
    hours = Decimal(str(shift_hours(start, end)))
    servers = math.ceil(event.guest_count / 20)
    chefs = chefs_needed(event.guest_count)
    amount = hours * (servers * SERVER_RATE + chefs * CHEF_RATE)
    return QuoteLine(f"Staff: {servers} servers and {chefs} chefs, {hours} h", money(amount))


def build_quote(event: Event) -> Quote:
    """Food and staff lines followed by the service charge on both."""
    quote = Quote(event.event_id, [food_line(event), staff_line(event)])
    charge = money(quote.total * SERVICE_CHARGE)
    quote.lines.append(QuoteLine("Service charge", charge))
    return quote


def deposit(quote: Quote) -> Decimal:
    """Deposit due when the client accepts the quote."""
    return money(quote.total * DEPOSIT_SHARE)


def quote_text(quote: Quote) -> str:
    """The quote as a plain-text table for the client email."""
    width = 60
    out = [f"{'Item':<46}{'Amount':>14}", "-" * width]
    total = Decimal("0")
    for line in quote.lines:
        out.append(f"{line.description:<46}{line.amount:>14.2f}")
        total += line.amount
    out.append("-" * width)
    out.append(f"{'Total':<46}{total:>14.2f}")
    return "\n".join(out)
