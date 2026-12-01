"""Subscription billing with day-based proration when the plan changes.

A billing period runs from its start date (included) to its end date
(excluded). Changing plan on a day credits the old plan and charges the new
plan for the days from that day to the end of the period. Credits are kept
on the account and used against the next renewal invoice.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
PLANS = {"basic": Decimal("10.00"), "pro": Decimal("30.00"), "team": Decimal("90.00")}


def add_month(day: date) -> date:
    """Return the same day of the next month, clamped to that month's last day.

    2026-01-31 -> 2026-02-28, 2028-01-31 -> 2028-02-29, 2026-12-15 -> 2027-01-15.
    """
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def days_in_period(start: date, end: date) -> int:
    """Return the number of days from start (included) to end (excluded).

    Raises ValueError when end is not after start.
    """
    if end <= start:
        raise ValueError("period end must be after its start")
    return (end - start).days


def remaining_days(on: date, start: date, end: date) -> int:
    """Return the days from `on` (included) to end (excluded).

    `on` must satisfy start <= on < end, otherwise ValueError.
    """
    if on < start or on >= end:
        raise ValueError("date outside the billing period")
    return (end - on).days


def prorate(amount: Decimal, days: int, total_days: int) -> Decimal:
    """Return amount * days / total_days rounded half up to cents.

    total_days must be > 0 and days must be within 0..total_days inclusive,
    otherwise ValueError.
    """
    if total_days <= 0:
        raise ValueError("total_days must be positive")
    if days < 0 or days > total_days:
        raise ValueError("days must be between 0 and total_days")
    return (amount * days / total_days).quantize(CENT, rounding=ROUND_HALF_UP)


def proration_for_change(
    old_price: Decimal, new_price: Decimal, start: date, end: date, on: date
) -> Decimal:
    """Return the net amount for switching from old_price to new_price on `on`.

    It is prorate(new_price) - prorate(old_price) over the remaining days,
    each side rounded separately. Positive means the customer pays, negative
    means the customer receives a credit.
    """
    left = remaining_days(on, start, end)
    total = days_in_period(start, end)
    return prorate(new_price, left, total) - prorate(old_price, left, total)


class Subscription:
    """One customer's subscription and its billing history."""

    def __init__(
        self,
        plan: str,
        period_start: date,
        period_end: date,
        plans: dict[str, Decimal] | None = None,
    ) -> None:
        source = PLANS if plans is None else plans
        self.plans = {name.strip().lower(): Decimal(price) for name, price in source.items()}
        self.plan: str | None = self._plan_key(plan)
        days_in_period(period_start, period_end)
        self.period_start = period_start
        self.period_end = period_end
        self.credit = Decimal("0.00")
        self.events: list[tuple[date, str, str, Decimal]] = []

    def _plan_key(self, name: str) -> str:
        key = name.strip().lower()
        if key not in self.plans:
            raise KeyError(key)
        return key

    def _require_active(self) -> str:
        if self.plan is None:
            raise RuntimeError("subscription is cancelled")
        return self.plan

    def change_plan(self, new_plan: str, on: date) -> Decimal:
        """Switch plan on `on` and return the signed net amount.

        Plan names are case-insensitive; an unknown plan raises KeyError and
        switching to the current plan raises ValueError. A negative result is
        added to self.credit. The event (on, 'change', new plan, net) is
        recorded. Raises RuntimeError after cancellation.
        """
        current = self._require_active()
        target = self._plan_key(new_plan)
        if target == current:
            raise ValueError("already on this plan")
        net = proration_for_change(
            self.plans[current], self.plans[target], self.period_start, self.period_end, on
        )
        if net < 0:
            self.credit += -net
        self.plan = target
        self.events.append((on, "change", target, net))
        return net

    def renew(self) -> Decimal:
        """Move to the next period and return the amount due for it.

        The new period starts at the old end and ends add_month(old end). The
        full plan price is reduced by the available credit; the amount due is
        never negative and unused credit stays on the account. Records
        (new start, 'renew', plan, due). Raises RuntimeError after cancellation.
        """
        current = self._require_active()
        self.period_start = self.period_end
        self.period_end = add_month(self.period_end)
        price = self.plans[current]
        used = min(price, self.credit)
        self.credit -= used
        due = price - used
        self.events.append((self.period_start, "renew", current, due))
        return due

    def cancel(self, on: date) -> Decimal:
        """Cancel on `on` and return the refund: unused days of the plan plus any credit.

        The credit is reset to zero and the plan becomes None. Records
        (on, 'cancel', old plan, refund). Raises RuntimeError if already cancelled.
        """
        current = self._require_active()
        left = remaining_days(on, self.period_start, self.period_end)
        total = days_in_period(self.period_start, self.period_end)
        refund = prorate(self.plans[current], left, total) + self.credit
        self.credit = Decimal("0.00")
        self.plan = None
        self.events.append((on, "cancel", current, refund))
        return refund
