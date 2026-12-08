"""Sales commission with a qualification gate and accelerators above quota.

Commission is marginal: sales up to quota earn the base rate, sales between
quota and ACCEL_STEP * quota earn base * 1.5, and sales above that earn
base * 2. Nothing is paid when sales are below GATE * quota (exact ratio).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

GATE = Decimal("0.5")
ACCEL_STEP = Decimal("1.5")
MULTIPLIERS = (Decimal("1"), Decimal("1.5"), Decimal("2"))


def attainment(sales: Decimal, quota: Decimal) -> Decimal:
    """Return sales / quota as a percentage rounded half up to one decimal place.

    Raises ValueError when quota is not positive or sales is negative.
    """
    if quota <= 0:
        raise ValueError("quota must be positive")
    if sales < 0:
        raise ValueError("sales cannot be negative")
    return (sales * 100 / quota).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def commission_bands(quota: Decimal) -> list[tuple[Decimal, Decimal | None, Decimal]]:
    """Return the bands as (lower, upper, multiplier); the last upper is None (open).

    A band covers sales above lower up to and including upper.
    """
    step = quota * ACCEL_STEP
    return [
        (Decimal("0"), quota, MULTIPLIERS[0]),
        (quota, step, MULTIPLIERS[1]),
        (step, None, MULTIPLIERS[2]),
    ]


def commission(sales: Decimal, quota: Decimal, base_rate: Decimal) -> Decimal:
    """Return the commission on sales, rounded half up to cents.

    Returns 0.00 when sales / quota is below GATE (exactly GATE qualifies).
    base_rate is a fraction (0.05 means 5%) and must be within 0..1
    inclusive, otherwise ValueError. quota and sales are checked as in
    attainment().
    """
    attainment(sales, quota)
    if base_rate < 0 or base_rate > 1:
        raise ValueError("base rate must be between 0 and 1")
    if sales < quota * GATE:
        return Decimal("0.00")
    total = Decimal("0")
    for lower, upper, multiplier in commission_bands(quota):
        if sales <= lower:
            break
        top = sales if upper is None else min(sales, upper)
        total += (top - lower) * base_rate * multiplier
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Deal:
    deal_id: str
    rep: str
    amount: Decimal
    closed_on: date
    cancelled: bool = False


class CommissionBook:
    """Closed deals per sales rep; rep names are compared case-insensitively."""

    def __init__(self) -> None:
        self.deals: dict[str, Deal] = {}

    def add_deal(self, deal_id: str, rep: str, amount: Decimal, closed_on: date) -> Deal:
        """Record a closed deal and return it.

        The rep name is stored stripped and lower-cased. amount must be > 0
        and deal_id must be new, otherwise ValueError.
        """
        if amount <= 0:
            raise ValueError("deal amount must be positive")
        if deal_id in self.deals:
            raise ValueError(f"duplicate deal {deal_id}")
        deal = Deal(deal_id, rep.strip().lower(), amount, closed_on)
        self.deals[deal_id] = deal
        return deal

    def cancel(self, deal_id: str) -> Decimal:
        """Mark a deal cancelled and return its amount.

        Raises KeyError for an unknown deal and RuntimeError when the deal is
        already cancelled.
        """
        deal = self.deals[deal_id]
        if deal.cancelled:
            raise RuntimeError("deal already cancelled")
        deal.cancelled = True
        return deal.amount

    def sales_for(self, rep: str, start: date, end: date) -> Decimal:
        """Return the rep's non-cancelled deal total closed in start..end, both inclusive."""
        name = rep.strip().lower()
        total = Decimal("0")
        for deal in self.deals.values():
            if deal.rep == name and not deal.cancelled and start <= deal.closed_on <= end:
                total += deal.amount
        return total

    def payout(self, rep: str, start: date, end: date, quota: Decimal, base_rate: Decimal) -> Decimal:
        """Return commission() on the rep's sales in the period."""
        return commission(self.sales_for(rep, start, end), quota, base_rate)

    def leaderboard(self, start: date, end: date) -> list[tuple[str, Decimal]]:
        """Return (rep, sales) for reps with sales in the period.

        Sorted by sales, highest first; equal sales are ordered by rep name
        A to Z. Reps whose only deals are cancelled or outside the period are
        left out.
        """
        totals: dict[str, Decimal] = {}
        for deal in self.deals.values():
            if deal.cancelled or not start <= deal.closed_on <= end:
                continue
            totals[deal.rep] = totals.get(deal.rep, Decimal("0")) + deal.amount
        return sorted(totals.items(), key=lambda item: (-item[1], item[0]))
