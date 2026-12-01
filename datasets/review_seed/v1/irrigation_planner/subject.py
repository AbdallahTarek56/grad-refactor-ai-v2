"""Garden irrigation planner that waters each zone only for what rain did not cover."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

SOIL_FACTORS = {"sand": 1.3, "loam": 1.0, "clay": 0.8}
SKIP_RAIN_MM = 6.0
MIN_USEFUL_RAIN_MM = 2.0
MAX_USEFUL_RAIN_MM = 25.0
RAIN_EFFICIENCY = 0.8


@dataclass
class Zone:
    name: str
    area_m2: float
    soil: str
    weekly_need_mm: float
    flow_l_per_min: float


def normalize_soil(soil: str) -> str:
    """Return the soil name stripped and lower-cased; raise ValueError if it is not in SOIL_FACTORS."""
    key = soil.strip().lower()
    if key not in SOIL_FACTORS:
        raise ValueError(f"unknown soil type: {soil!r}")
    return key


def rainfall_in_window(readings: dict[date, float], end: date, days: int) -> float:
    """Return total rain in mm over the `days` days ending on `end`, both ends inclusive.

    The window is end - (days - 1) up to end. Days without a reading count as 0.
    Raises ValueError when days is below 1 or a reading inside the window is negative.
    Readings outside the window are ignored.
    """
    if days < 1:
        raise ValueError("days must be at least 1")
    total = 0.0
    for offset in range(days):
        amount = readings.get(end - timedelta(days=offset), 0.0)
        if amount < 0:
            raise ValueError("rainfall cannot be negative")
        total += amount
    return round(total, 2)


def effective_rain(rain_mm: float) -> float:
    """Return how much of one day's rain the soil keeps, in mm, rounded to 2 decimals.

    Rain below MIN_USEFUL_RAIN_MM (2 mm, exclusive) evaporates and counts 0. Rain
    above MAX_USEFUL_RAIN_MM (25 mm) runs off, so only the first 25 mm count. The
    counted part is multiplied by RAIN_EFFICIENCY (0.8).
    """
    if rain_mm < MIN_USEFUL_RAIN_MM:
        return 0.0
    return round(min(rain_mm, MAX_USEFUL_RAIN_MM) * RAIN_EFFICIENCY, 2)


def deficit_mm(zone: Zone, effective_rain_mm: float, irrigated_mm: float = 0.0) -> float:
    """Return the water still missing this week in mm, never below 0, rounded to 1 decimal.

    The need is weekly_need_mm times the soil factor of the zone; rain and water
    already given are subtracted from it.
    """
    need = zone.weekly_need_mm * SOIL_FACTORS[normalize_soil(zone.soil)]
    missing = need - effective_rain_mm - irrigated_mm
    return max(0.0, round(missing, 1))


def liters_for(zone: Zone, depth_mm: float) -> float:
    """Return liters needed to give `depth_mm` over the zone (1 mm on 1 m2 is 1 liter), rounded to 1 decimal."""
    return round(depth_mm * zone.area_m2, 1)


def minutes_for(zone: Zone, depth_mm: float) -> int:
    """Return whole minutes of watering for `depth_mm`, rounded up.

    Raises ValueError when the zone's flow is 0 or negative. A depth of 0 gives 0.
    """
    if zone.flow_l_per_min <= 0:
        raise ValueError("flow must be positive")
    return math.ceil(liters_for(zone, depth_mm) / zone.flow_l_per_min)


def should_skip(readings: dict[date, float], today: date, threshold: float = SKIP_RAIN_MM) -> bool:
    """Return True when rain on `today` plus the day before is at least `threshold` mm."""
    return rainfall_in_window(readings, today, 2) >= threshold


def plan_week(
    zones: list[Zone],
    readings: dict[date, float],
    today: date,
    max_minutes: int = 60,
) -> list[tuple[str, int]]:
    """Return (zone name, minutes) pairs to water today.

    Returns an empty list when should_skip is true. Otherwise each zone's effective
    rain is the sum of effective_rain for each of the 7 days ending today, its
    deficit is turned into minutes and capped at `max_minutes`. Zones needing 0
    minutes are left out. Sorted by minutes descending, then by name ascending.
    """
    if should_skip(readings, today):
        return []
    stored = sum(
        effective_rain(readings.get(today - timedelta(days=offset), 0.0)) for offset in range(7)
    )
    plan = []
    for zone in zones:
        minutes = min(minutes_for(zone, deficit_mm(zone, stored)), max_minutes)
        if minutes > 0:
            plan.append((zone.name, minutes))
    plan.sort(key=lambda item: (-item[1], item[0]))
    return plan


@dataclass
class WateringLog:
    """Record of watering runs per zone."""

    runs: dict[str, list[tuple[date, int]]] = field(default_factory=dict)

    def record(self, zone_name: str, day: date, minutes: int) -> int:
        """Store a run and return the zone's total logged minutes; minutes must be above 0 or ValueError."""
        if minutes <= 0:
            raise ValueError("minutes must be positive")
        self.runs.setdefault(zone_name, []).append((day, minutes))
        return sum(m for _, m in self.runs[zone_name])

    def minutes_between(self, zone_name: str, start: date, end: date) -> int:
        """Return minutes logged for a zone from `start` to `end`, both inclusive (0 if none)."""
        return sum(m for d, m in self.runs.get(zone_name, []) if start <= d <= end)

    def last_watered(self, zone_name: str) -> date | None:
        """Return the latest day the zone was watered, or None if it never was."""
        days = [d for d, _ in self.runs.get(zone_name, [])]
        return max(days) if days else None
