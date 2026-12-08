"""Simple and compound interest for loans, with day-count conventions.

A Loan accrues simple interest on its principal between events. Unpaid
interest only earns interest after it is capitalized, which is how a
compounding loan is modelled. All money results are rounded half up to cents.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
CONVENTIONS = {"ACT/365": 365, "30/360": 360}
COMPOUNDING_PERIODS = (1, 2, 4, 12, 365)


def to_cents(value: Decimal) -> Decimal:
    """Round value half up to two decimal places."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def days_between(start: date, end: date, convention: str = "ACT/365") -> int:
    """Count days from start to end under a day-count convention (case-insensitive).

    'ACT/365' counts actual calendar days. '30/360' treats every month as 30
    days: a start day of 31 becomes 30, and an end day of 31 becomes 30 only
    when the (adjusted) start day is 30. end before start raises ValueError;
    an unknown convention raises ValueError.
    """
    name = convention.strip().upper()
    if name not in CONVENTIONS:
        raise ValueError(f"unknown convention {convention!r}")
    if end < start:
        raise ValueError("end is before start")
    if name == "ACT/365":
        return (end - start).days
    d1 = min(start.day, 30)
    d2 = 30 if end.day == 31 and d1 == 30 else end.day
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def simple_interest(principal: Decimal, annual_percent: Decimal, days: int, basis: int = 365) -> Decimal:
    """Return principal * rate * days / basis, rounded half up to cents.

    basis must be 360 or 365 and days must be >= 0, otherwise ValueError.
    """
    if basis not in (360, 365):
        raise ValueError("basis must be 360 or 365")
    if days < 0:
        raise ValueError("days cannot be negative")
    return to_cents(principal * annual_percent / 100 * days / basis)


def compound_amount(principal: Decimal, annual_percent: Decimal, years: int, periods_per_year: int) -> Decimal:
    """Return principal * (1 + rate / m) ** (m * years), rounded half up to cents.

    periods_per_year (m) must be one of COMPOUNDING_PERIODS and years must be
    >= 0, otherwise ValueError. Zero years returns the principal.
    """
    if periods_per_year not in COMPOUNDING_PERIODS:
        raise ValueError("unsupported compounding frequency")
    if years < 0:
        raise ValueError("years cannot be negative")
    period_rate = annual_percent / 100 / periods_per_year
    return to_cents(principal * (1 + period_rate) ** (periods_per_year * years))


def effective_annual_rate(annual_percent: Decimal, periods_per_year: int) -> Decimal:
    """Return the effective annual rate in percent, rounded half up to 4 places."""
    if periods_per_year not in COMPOUNDING_PERIODS:
        raise ValueError("unsupported compounding frequency")
    growth = (1 + annual_percent / 100 / periods_per_year) ** periods_per_year
    return ((growth - 1) * 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


class Loan:
    """A loan that accrues simple interest and applies payments interest first."""

    def __init__(self, principal: Decimal, annual_percent: Decimal, start: date, convention: str = "ACT/365") -> None:
        if principal <= 0:
            raise ValueError("principal must be positive")
        self.convention = convention.strip().upper()
        if self.convention not in CONVENTIONS:
            raise ValueError(f"unknown convention {convention!r}")
        self.principal = to_cents(principal)
        self.annual_percent = annual_percent
        self.last_date = start
        self.accrued = Decimal("0.00")
        self.payments: list[tuple[date, Decimal]] = []

    def _interest_until(self, day: date) -> Decimal:
        if day < self.last_date:
            raise ValueError("date is before the last event")
        days = days_between(self.last_date, day, self.convention)
        return simple_interest(self.principal, self.annual_percent, days, CONVENTIONS[self.convention])

    def accrue_to(self, day: date) -> Decimal:
        """Add the simple interest from the last event to day and return it.

        Moves the last event date to day. A day before the last event raises
        ValueError; the same day adds 0.00.
        """
        interest = self._interest_until(day)
        self.accrued += interest
        self.last_date = day
        return interest

    def capitalize(self, day: date) -> Decimal:
        """Accrue to day, move all accrued interest into principal and return that amount."""
        self.accrue_to(day)
        moved = self.accrued
        self.principal += moved
        self.accrued = Decimal("0.00")
        return moved

    def payoff_amount(self, day: date) -> Decimal:
        """Return principal + accrued + interest up to day, without changing the loan."""
        return self.principal + self.accrued + self._interest_until(day)

    def pay(self, day: date, amount: Decimal) -> tuple[Decimal, Decimal]:
        """Apply a payment and return (interest part, principal part).

        Interest accrues to day first. The payment covers accrued interest
        before principal. amount must be > 0 and at most payoff_amount(day),
        otherwise ValueError (checked before anything changes). The payment
        is appended to self.payments.
        """
        if amount <= 0:
            raise ValueError("payment must be positive")
        if amount > self.payoff_amount(day):
            raise ValueError("payment exceeds the payoff amount")
        self.accrue_to(day)
        interest_part = min(amount, self.accrued)
        principal_part = amount - interest_part
        self.accrued -= interest_part
        self.principal -= principal_part
        self.payments.append((day, amount))
        return interest_part, principal_part

    def is_paid_off(self) -> bool:
        """Return True when both principal and accrued interest are zero."""
        return self.principal == 0 and self.accrued == 0
