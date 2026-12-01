"""Records kept by the farm office."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Field:
    """A plot of the farm and the crop growing on it this season."""

    field_id: str
    name: str
    area_ha: float
    crop: str


@dataclass(frozen=True)
class HarvestEntry:
    """One load brought from a field to the packing shed and weighed there.

    ``gross_kg`` is the shed-scale reading, crates included. ``moisture_pct``
    is measured for grain only and is None for fresh produce.
    """

    entry_id: str
    field_id: str
    crop: str
    picked_on: date
    crates: int
    gross_kg: float
    moisture_pct: float | None = None


@dataclass
class Lot:
    """Graded produce in the cold store, waiting to be sold."""

    lot_id: str
    crop: str
    grade: str
    harvested: date
    remaining_kg: float
    defect_rate: float
    mean_unit_g: float


@dataclass(frozen=True)
class OrderLine:
    """Kilograms of one crop wanted by a buyer, at a minimum grade."""

    crop: str
    min_grade: str
    kg: float


@dataclass
class MarketOrder:
    """An order from a market trader or a shop."""

    order_id: str
    buyer: str
    lines: list[OrderLine] = field(default_factory=list)

    def total_kg(self) -> float:
        """Kilograms over all lines of the order."""
        return sum(line.kg for line in self.lines)
