"""Recycling drop-off rewards: points per kg, tiers, a daily cap and expiring points."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

RATES = {"plastic": 10, "glass": 6, "paper": 4, "metal": 15}  # points per kg
ALIASES = {"pet": "plastic", "cans": "metal", "cardboard": "paper", "bottles": "glass"}
TIERS = [(0, "bronze", 1.0), (500, "silver", 1.1), (2000, "gold", 1.25)]
MAX_KG_PER_DROP = 50.0
DAILY_CAP = 300
POINT_LIFETIME = timedelta(days=365)


def normalize_material(name: str) -> str:
    """Return the canonical material for a name: trimmed, lower-cased, aliases resolved.

    Raises ValueError for anything that is not a known material or alias.
    """
    key = name.strip().lower()
    key = ALIASES.get(key, key)
    if key not in RATES:
        raise ValueError(f"unknown material: {name!r}")
    return key


def base_points(material: str, kg: float) -> int:
    """Return floor(kg * rate) for a material.

    kg must be above 0 and at most MAX_KG_PER_DROP (50, inclusive), otherwise
    ValueError.
    """
    if not 0 < kg <= MAX_KG_PER_DROP:
        raise ValueError("kg must be in (0, 50]")
    return math.floor(round(kg * RATES[normalize_material(material)], 6))


def tier_for(lifetime_points: int) -> tuple[str, float]:
    """Return (tier name, multiplier) for lifetime points; each threshold is inclusive (500 is silver)."""
    name, multiplier = TIERS[0][1], TIERS[0][2]
    for threshold, tier_name, tier_multiplier in TIERS:
        if lifetime_points >= threshold:
            name, multiplier = tier_name, tier_multiplier
    return name, multiplier


@dataclass
class RewardsAccount:
    member: str
    lifetime_points: int = 0
    lots: list[list] = field(default_factory=list)  # [earned_on, points_left]
    daily_awarded: dict[date, int] = field(default_factory=dict)

    def drop_off(self, material: str, kg: float, on: date) -> int:
        """Award points for a drop-off and return the points added.

        Points are floor(base_points * multiplier of the tier held before this
        drop-off), then limited so the day's total never passes DAILY_CAP (300).
        Awarded points form a new lot and are added to lifetime_points. A drop-off
        that earns 0 points adds no lot.
        """
        _, multiplier = tier_for(self.lifetime_points)
        earned = math.floor(round(base_points(material, kg) * multiplier, 6))
        already = self.daily_awarded.get(on, 0)
        awarded = max(0, min(earned, DAILY_CAP - already))
        if awarded > 0:
            self.lots.append([on, awarded])
            self.daily_awarded[on] = already + awarded
            self.lifetime_points += awarded
        return awarded

    def _live_lots(self, on: date) -> list[list]:
        return [lot for lot in self.lots if on < lot[0] + POINT_LIFETIME and lot[1] > 0]

    def balance(self, on: date) -> int:
        """Return spendable points on `on`; a lot expires 365 days after it was earned (on that day it is gone)."""
        return sum(lot[1] for lot in self._live_lots(on))

    def redeem(self, points: int, on: date) -> int:
        """Spend points, oldest live lots first, and return the balance left.

        Raises ValueError for points below 1 or more than the balance; nothing is
        spent then. lifetime_points is not reduced by spending.
        """
        if points < 1:
            raise ValueError("points must be at least 1")
        if points > self.balance(on):
            raise ValueError("not enough points")
        remaining = points
        for lot in sorted(self._live_lots(on), key=lambda lot: lot[0]):
            used = min(lot[1], remaining)
            lot[1] -= used
            remaining -= used
            if remaining == 0:
                break
        return self.balance(on)

    def expiring_within(self, on: date, days: int) -> int:
        """Return live points that expire after `on` and no later than `on` + days (inclusive)."""
        limit = on + timedelta(days=days)
        return sum(lot[1] for lot in self._live_lots(on) if lot[0] + POINT_LIFETIME <= limit)


def leaderboard(accounts: list[RewardsAccount], top: int = 3) -> list[tuple[str, int]]:
    """Return up to `top` (member, lifetime points), highest first, ties by member name ascending."""
    ranked = sorted(accounts, key=lambda a: (-a.lifetime_points, a.member))
    return [(a.member, a.lifetime_points) for a in ranked[:top]]
