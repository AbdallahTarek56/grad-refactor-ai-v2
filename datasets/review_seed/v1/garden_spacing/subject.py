"""Vegetable garden bed spacing: how many plants fit and how many seeds to sow."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# crop -> (spacing within a row, spacing between rows), in cm
SPACING_CM = {
    "carrot": (5, 20),
    "lettuce": (25, 30),
    "tomato": (60, 90),
    "onion": (10, 25),
    "bean": (15, 45),
    "potato": (30, 70),
}
BAD_NEIGHBOURS = {frozenset({"bean", "onion"}), frozenset({"tomato", "potato"})}


def crop_key(crop: str) -> str:
    """Return the crop name trimmed and lower-cased; ValueError if it has no spacing entry."""
    key = crop.strip().lower()
    if key not in SPACING_CM:
        raise ValueError(f"unknown crop: {crop!r}")
    return key


def plants_along(length_cm: float, spacing_cm: float, edge_cm: float = 0) -> int:
    """Return how many plants fit on a line, with one plant at each end of the usable part.

    The usable part is length - 2 * edge. It holds floor(usable / spacing) + 1
    plants; a negative usable length holds 0. spacing must be positive, else
    ValueError.
    """
    if spacing_cm <= 0:
        raise ValueError("spacing must be positive")
    usable = length_cm - 2 * edge_cm
    if usable < 0:
        return 0
    return math.floor(round(usable / spacing_cm, 9)) + 1


def grid_count(crop: str, width_cm: float, length_cm: float, edge_cm: float = 5) -> int:
    """Return plants of one crop in a rectangle: rows across the width, plants along each row.

    Rows use the between-row spacing across width_cm, plants in a row use the
    in-row spacing along length_cm; both keep edge_cm free at each side.
    """
    in_row, between_rows = SPACING_CM[crop_key(crop)]
    rows = plants_along(width_cm, between_rows, edge_cm)
    return rows * plants_along(length_cm, in_row, edge_cm)


def seeds_needed(plants: int, germination_pct: float, seeds_per_spot: int = 1) -> int:
    """Return seeds to buy: plants * seeds_per_spot / (germination_pct / 100), rounded up.

    germination_pct must be above 0 and at most 100, otherwise ValueError.
    """
    if not 0 < germination_pct <= 100:
        raise ValueError("germination must be in (0, 100]")
    return math.ceil(round(plants * seeds_per_spot * 100 / germination_pct, 9))


def conflicts(crops: list[str]) -> list[tuple[str, str]]:
    """Return every bad-neighbour pair present in `crops` as (a, b) with a < b, sorted."""
    present = {crop_key(c) for c in crops}
    pairs = []
    for pair in BAD_NEIGHBOURS:
        if pair <= present:
            a, b = sorted(pair)
            pairs.append((a, b))
    return sorted(pairs)


@dataclass
class Bed:
    """A raised bed divided into sections along its length, one crop per section."""

    name: str
    width_cm: float
    length_cm: float
    sections: list[tuple[str, float]] = field(default_factory=list)

    @property
    def remaining_cm(self) -> float:
        """Return bed length not yet given to a section."""
        return self.length_cm - sum(length for _, length in self.sections)

    @property
    def area_m2(self) -> float:
        """Return width * length in square meters, rounded to 2 decimals."""
        return round(self.width_cm * self.length_cm / 10_000, 2)

    def add_section(self, crop: str, length_cm: float) -> float:
        """Append a section and return the length left afterwards.

        Raises ValueError when length_cm is not positive, longer than what is left
        (using all of it is fine), or when the crop is a bad neighbour of the
        previous section's crop. Nothing is added on error.
        """
        key = crop_key(crop)
        if length_cm <= 0 or length_cm > self.remaining_cm:
            raise ValueError("section does not fit")
        if self.sections and frozenset({key, self.sections[-1][0]}) in BAD_NEIGHBOURS:
            raise ValueError(f"{key} should not grow next to {self.sections[-1][0]}")
        self.sections.append((key, length_cm))
        return self.remaining_cm

    def plant_counts(self, edge_cm: float = 5) -> dict[str, int]:
        """Return total plants per crop over all sections (a crop in two sections is summed)."""
        counts: dict[str, int] = {}
        for crop, length in self.sections:
            counts[crop] = counts.get(crop, 0) + grid_count(crop, self.width_cm, length, edge_cm)
        return counts
