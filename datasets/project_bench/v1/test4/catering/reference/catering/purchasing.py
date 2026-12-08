"""Scaling recipes to guest numbers and turning the result into a supplier order."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from catering.events import Event, portions_by_dish

OVERAGE = 0.05


@dataclass(frozen=True)
class Ingredient:
    """An ingredient line of a recipe, in the catalogue's unit for it."""

    name: str
    quantity: float


@dataclass(frozen=True)
class Recipe:
    """How to make ``serves`` portions of a dish."""

    dish: str
    serves: int
    ingredients: tuple[Ingredient, ...]


@dataclass(frozen=True)
class CatalogueItem:
    """How a supplier sells an ingredient: whole packs of ``pack_size`` units."""

    name: str
    pack_size: float
    pack_price: Decimal


@dataclass(frozen=True)
class OrderLine:
    """Packs of one ingredient to order and what they cost."""

    ingredient: str
    packs: int
    cost: Decimal


def scale(recipe: Recipe, portions: int) -> dict[str, float]:
    """Quantity of each ingredient for ``portions`` portions, plus the kitchen overage."""
    factor = portions / recipe.serves * (1 + OVERAGE)
    return {item.name: item.quantity * factor for item in recipe.ingredients}


def requirements(events: Iterable[Event], recipes: dict[str, Recipe]) -> dict[str, float]:
    """Total quantity of every ingredient needed for all the events together."""
    totals: dict[str, float] = {}
    for event in events:
        for dish, portions in portions_by_dish(event).items():
            if dish not in recipes:
                raise KeyError(f"no recipe for {dish}")
            for name, quantity in scale(recipes[dish], portions).items():
                totals[name] = totals.get(name, 0.0) + quantity
    return totals


def packs_to_buy(needed: float, pack_size: float, on_hand: float = 0.0) -> int:
    """Whole packs to order so that the stock on hand plus the order covers ``needed``."""
    if pack_size <= 0:
        raise ValueError("pack size must be positive")
    shortfall = needed - on_hand
    if shortfall <= 0:
        return 0
    return int(-(-shortfall // pack_size))


def purchase_order(
    needed: dict[str, float],
    catalogue: dict[str, CatalogueItem],
    stock: dict[str, float],
) -> list[OrderLine]:
    """Order lines, by ingredient name, for everything not covered by stock."""
    lines = []
    for name in sorted(needed):
        item = catalogue[name]
        packs = packs_to_buy(needed[name], item.pack_size, stock.get(name, 0.0))
        if packs:
            lines.append(OrderLine(name, packs, item.pack_price * packs))
    return lines


def order_text(lines: list[OrderLine]) -> str:
    """The order as a plain-text table for emailing to the supplier."""
    width = 40
    out = [f"{'Ingredient':<24}{'Packs':>6}{'Cost':>10}", "-" * width]
    total = Decimal("0")
    for line in lines:
        out.append(f"{line.ingredient:<24}{line.packs:>6}{line.cost:>10.2f}")
        total += line.cost
    out.append("-" * width)
    out.append(f"{'Total':<30}{total:>10.2f}")
    return "\n".join(out)
