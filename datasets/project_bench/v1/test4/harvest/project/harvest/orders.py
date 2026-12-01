"""Filling market orders from graded stock and pricing them."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from harvest.grading import GRADES, MAX_DEFECTS, MIN_UNIT_G
from harvest.models import Lot, MarketOrder, OrderLine
from harvest.pricing import PriceList, apply_discount, line_total

#: Orders of at least this many kilograms in total get the volume discount.
VOLUME_DISCOUNT_KG = Decimal(500)
#: The volume discount, in percent.
VOLUME_DISCOUNT_PCT = Decimal(5)
#: Kilograms of produce that go into one crate.
CRATE_CAPACITY_KG = 18.0


class ShortStock(Exception):
    """Raised when the store cannot cover an order line."""


@dataclass(frozen=True)
class Pick:
    """Kilograms taken from one lot for one order line."""

    lot_id: str
    kg: float


def _lot_qualifies(lot: Lot, minimum: str) -> bool:
    """True when a lot is good enough for a line asking for ``minimum``."""
    sizes = MIN_UNIT_G[lot.crop]
    for grade in GRADES[: GRADES.index(minimum) + 1]:
        if lot.defect_rate <= MAX_DEFECTS[grade] and lot.mean_unit_g >= sizes[grade]:
            return True
    return False


def allocate(line: OrderLine, lots: list[Lot]) -> list[Pick]:
    """Take stock for one order line, oldest qualifying lots first.

    Each lot used is drawn down by the kilograms taken from it. When the
    qualifying lots cannot cover the line, ShortStock is raised and no lot
    is touched.
    """
    candidates = [
        lot
        for lot in lots
        if lot.crop == line.crop and lot.remaining_kg > 0 and _lot_qualifies(lot, line.min_grade)
    ]
    available = sum(lot.remaining_kg for lot in candidates)
    if available < line.kg:
        raise ShortStock(f"{line.crop} {line.min_grade}: {available} kg of {line.kg} kg")
    picks: list[Pick] = []
    needed = line.kg
    for lot in sorted(candidates, key=lambda lot: lot.harvested):
        take = min(lot.remaining_kg, needed)
        lot.remaining_kg -= needed
        needed -= take
        picks.append(Pick(lot.lot_id, take))
        if needed <= 0:
            break
    return picks


def fill_order(order: MarketOrder, lots: list[Lot]) -> list[list[Pick]]:
    """Allocate every line of an order, in line order.

    The order is filled completely or not at all: if a later line is short,
    the stock taken for earlier lines is put back before ShortStock is raised.
    """
    before = {lot.lot_id: lot.remaining_kg for lot in lots}
    try:
        return [allocate(line, lots) for line in order.lines]
    except ShortStock:
        for lot in lots:
            lot.remaining_kg = before[lot.lot_id]
        raise


def invoice_total(order: MarketOrder, prices: PriceList) -> Decimal:
    """Amount due for an order, each line priced at its ordered grade.

    Orders of VOLUME_DISCOUNT_KG or more in total get VOLUME_DISCOUNT_PCT off
    the sum of the lines.
    """
    total = Decimal(0)
    for line in order.lines:
        total += line_total(prices.price(line.crop, line.min_grade), Decimal(str(line.kg)))
    if Decimal(str(order.total_kg())) >= VOLUME_DISCOUNT_KG:
        total = apply_discount(total, VOLUME_DISCOUNT_PCT)
    return total


def crates_needed(kg: float) -> int:
    """Crates needed to pack a quantity of produce."""
    return math.ceil(kg / CRATE_CAPACITY_KG)


def packed_weight_kg(kg: float) -> float:
    """Weight loaded on the truck: the produce plus the crates it travels in."""
    return round(kg + crates_needed(kg) * 1.8, 2)
