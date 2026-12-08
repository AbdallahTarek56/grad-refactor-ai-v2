"""Loyalty points: tiered earning, first-in-first-out redemption and expiry.

Every purchase creates a batch of points. A batch expires EXPIRY_DAYS after
the day it was earned: on the expiry date itself the points are gone. The
tier is decided by the points earned in the 365 days that end on the given
day (the day itself included, the day 365 days earlier excluded).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

EXPIRY_DAYS = 365
TIER_WINDOW_DAYS = 365

# (name, minimum points in the window, earning multiplier), highest first.
TIERS = [
    ("GOLD", 5000, Decimal("2.0")),
    ("SILVER", 1000, Decimal("1.5")),
    ("BRONZE", 0, Decimal("1.0")),
]


def tier_for(points_in_window: int) -> str:
    """Return the tier name for the points earned in the window.

    A threshold is inclusive: exactly 1000 points is SILVER, 999 is BRONZE.
    Negative input raises ValueError.
    """
    if points_in_window < 0:
        raise ValueError("points cannot be negative")
    for name, minimum, _ in TIERS:
        if points_in_window >= minimum:
            return name
    return TIERS[-1][0]


def multiplier_for(tier: str) -> Decimal:
    """Return the earning multiplier of a tier; the name is case-insensitive.

    Raises ValueError for an unknown tier.
    """
    wanted = tier.strip().upper()
    for name, _, multiplier in TIERS:
        if name == wanted:
            return multiplier
    raise ValueError(f"unknown tier: {tier!r}")


def base_points(amount_spent: Decimal) -> int:
    """Return one point per whole currency unit spent (fractions are dropped).

    Raises ValueError for a negative amount.
    """
    if amount_spent < 0:
        raise ValueError("amount cannot be negative")
    return int(amount_spent)


@dataclass
class PointBatch:
    earned_on: date
    points: int
    remaining: int

    def expires_on(self) -> date:
        """Return the first day on which the batch is no longer usable."""
        return self.earned_on + timedelta(days=EXPIRY_DAYS)

    def is_live(self, on: date) -> bool:
        """Return True when the batch is usable on the given day (on < expires_on())."""
        return on < self.expires_on()


class LoyaltyAccount:
    """Point batches of one member, oldest first."""

    def __init__(self, member_id: str) -> None:
        self.member_id = member_id
        self.batches: list[PointBatch] = []
        self.redeemed_total = 0
        self.expired_total = 0

    def points_in_window(self, on: date) -> int:
        """Return points earned on days d with on - 365 days < d <= on."""
        start = on - timedelta(days=TIER_WINDOW_DAYS)
        total = 0
        for batch in self.batches:
            if start < batch.earned_on <= on:
                total += batch.points
        return total

    def tier(self, on: date) -> str:
        """Return the member's tier on the given day."""
        return tier_for(self.points_in_window(on))

    def earn(self, amount_spent: Decimal, on: date) -> int:
        """Record a purchase and return the points it earned.

        Points are base_points(amount_spent) times the multiplier of the tier
        held before this purchase, rounded down to a whole number. A purchase
        worth zero points adds no batch. Purchases must be recorded in date
        order: a date before the newest batch raises ValueError.
        """
        if self.batches and on < self.batches[-1].earned_on:
            raise ValueError("purchases must be recorded in date order")
        multiplier = multiplier_for(self.tier(on))
        points = int(base_points(amount_spent) * multiplier)
        if points == 0:
            return 0
        self.batches.append(PointBatch(on, points, points))
        return points

    def balance(self, on: date) -> int:
        """Return the unused points of the batches still live on the given day."""
        return sum(b.remaining for b in self.batches if b.is_live(on))

    def expire(self, on: date) -> int:
        """Zero every batch that is no longer live on the given day.

        Returns the number of points removed this call and adds it to
        expired_total. Calling it twice for the same day returns 0 the second time.
        """
        removed = 0
        for batch in self.batches:
            if not batch.is_live(on) and batch.remaining > 0:
                removed += batch.remaining
                batch.remaining = 0
        self.expired_total += removed
        return removed

    def redeem(self, points: int, on: date) -> list[tuple[date, int]]:
        """Spend points from the oldest live batches first.

        Expired batches are cleared with expire(on) before spending. points
        must be > 0 and no more than the balance, otherwise ValueError and
        nothing is spent. Returns (earned_on, points taken) for each batch
        touched, oldest first, and adds the points to redeemed_total.
        """
        if points <= 0:
            raise ValueError("redeem a positive number of points")
        self.expire(on)
        if points > self.balance(on):
            raise ValueError("not enough points")
        taken: list[tuple[date, int]] = []
        left = points
        for batch in self.batches:
            if left == 0:
                break
            use = min(batch.remaining, left)
            if use > 0:
                batch.remaining -= use
                left -= use
                taken.append((batch.earned_on, use))
        self.redeemed_total += points
        return taken

    def expiring_within(self, on: date, days: int) -> int:
        """Return unused points whose expiry date falls in (on, on + days], both ends as written.

        Points that already expired on or before `on` are not counted.
        Raises ValueError when days is negative.
        """
        if days < 0:
            raise ValueError("days cannot be negative")
        end = on + timedelta(days=days)
        return sum(b.remaining for b in self.batches if on < b.expires_on() <= end)
