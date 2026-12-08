"""Stargazing planner: dark time left in a night once a bright moon is up."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

SYNODIC_MONTH_DAYS = 29.53
PHASE_NAMES = [
    (0.03, "new"),
    (0.22, "waxing crescent"),
    (0.28, "first quarter"),
    (0.47, "waxing gibbous"),
    (0.53, "full"),
    (0.72, "waning gibbous"),
    (0.78, "last quarter"),
    (0.97, "waning crescent"),
    (1.0, "new"),
]


def _check_phase(phase: float) -> None:
    if not 0 <= phase < 1:
        raise ValueError("phase must be in [0, 1)")


def age_to_phase(age_days: float) -> float:
    """Return the phase (0 new, 0.5 full) for a moon age in days: (age / 29.53) mod 1, rounded to 4 decimals.

    Negative ages raise ValueError.
    """
    if age_days < 0:
        raise ValueError("age cannot be negative")
    return round((age_days / SYNODIC_MONTH_DAYS) % 1, 4)


def illumination(phase: float) -> float:
    """Return the lit fraction of the moon, (1 - cos(2 * pi * phase)) / 2, rounded to 3 decimals.

    Phase must be in [0, 1), otherwise ValueError.
    """
    _check_phase(phase)
    return round((1 - math.cos(2 * math.pi * phase)) / 2, 3)


def phase_name(phase: float) -> str:
    """Return the phase name; each name covers phases below its upper bound.

    Bounds: new < 0.03, waxing crescent < 0.22, first quarter < 0.28, waxing
    gibbous < 0.47, full < 0.53, waning gibbous < 0.72, last quarter < 0.78,
    waning crescent < 0.97, and new again up to 1. Phase outside [0, 1) raises
    ValueError.
    """
    _check_phase(phase)
    for upper, name in PHASE_NAMES:
        if phase < upper:
            return name
    return "new"


def moon_interval(moonrise: datetime, moonset: datetime) -> tuple[datetime, datetime]:
    """Return (rise, set) with the set moved one day later when it is not after the rise."""
    if moonset <= moonrise:
        moonset += timedelta(days=1)
    return moonrise, moonset


def overlap_minutes(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> int:
    """Return whole minutes shared by [a_start, a_end) and [b_start, b_end); 0 when they do not meet."""
    start, end = max(a_start, b_start), min(a_end, b_end)
    if end <= start:
        return 0
    return int((end - start).total_seconds() // 60)


def dark_minutes(
    dusk: datetime,
    dawn: datetime,
    moonrise: datetime,
    moonset: datetime,
    phase: float,
    bright_limit: float = 0.25,
) -> int:
    """Return minutes between dusk and dawn without a bright moon in the sky.

    The moon only spoils the sky when its illumination is above bright_limit
    (strictly). Raises ValueError when dawn is not after dusk.
    """
    if dawn <= dusk:
        raise ValueError("dawn must be after dusk")
    night = int((dawn - dusk).total_seconds() // 60)
    if illumination(phase) <= bright_limit:
        return night
    rise, set_ = moon_interval(moonrise, moonset)
    return night - overlap_minutes(dusk, dawn, rise, set_)


def longest_dark_stretch(dusk: datetime, dawn: datetime, moonrise: datetime, moonset: datetime) -> tuple[datetime, datetime] | None:
    """Return the longest moon-free part of the night as (start, end), ignoring moon brightness.

    When the two pieces before and after the moon are equally long the earlier
    one is returned. None when the moon is up all night.
    """
    rise, set_ = moon_interval(moonrise, moonset)
    pieces = []
    if rise > dusk:
        pieces.append((dusk, min(rise, dawn)))
    if set_ < dawn:
        pieces.append((max(set_, dusk), dawn))
    pieces = [p for p in pieces if p[1] > p[0]]
    if not pieces:
        return None
    return max(pieces, key=lambda p: (p[1] - p[0], -p[0].timestamp()))


@dataclass
class ObservingPlan:
    """Candidate nights with a score for each."""

    nights: dict[date, int] = field(default_factory=dict)

    def add_night(self, night: date, dark: int, cloud_pct: int) -> int:
        """Score a night as round(dark * (1 - cloud_pct / 100)) and store it; return the score.

        cloud_pct must be 0..100 inclusive and dark must not be negative, else
        ValueError. Adding a night again replaces its score.
        """
        if not 0 <= cloud_pct <= 100 or dark < 0:
            raise ValueError("cloud must be 0..100 and dark >= 0")
        score = round(dark * (1 - cloud_pct / 100))
        self.nights[night] = score
        return score

    def best_nights(self, count: int = 3, min_score: int = 1) -> list[date]:
        """Return up to `count` nights with score >= min_score, best first, earlier date on ties."""
        good = [(score, night) for night, score in self.nights.items() if score >= min_score]
        good.sort(key=lambda item: (-item[0], item[1]))
        return [night for _, night in good[:count]]
