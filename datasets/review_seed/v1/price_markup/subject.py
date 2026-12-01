"""Price list built from costs with markup bands, category overrides and charm pricing.

Markup is profit as a percentage of cost; margin is profit as a percentage
of the selling price. A markup of 25% is a margin of 20%. Money is Decimal
rounded half up to cents; percentages are rounded half up to 2 places.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
# (highest cost in the band, inclusive; markup percent). None closes the table.
MARKUP_BANDS: list[tuple[Decimal | None, Decimal]] = [
    (Decimal("10"), Decimal("100")),
    (Decimal("50"), Decimal("60")),
    (Decimal("200"), Decimal("40")),
    (None, Decimal("25")),
]


def _pct(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def markup_to_margin(markup: Decimal) -> Decimal:
    """Return the margin percent for a markup percent: markup / (100 + markup) * 100.

    markup must be above -100, otherwise ValueError.
    """
    if markup <= -100:
        raise ValueError("markup must be above -100")
    return _pct(markup / (100 + markup) * 100)


def margin_to_markup(margin: Decimal) -> Decimal:
    """Return the markup percent for a margin percent: margin / (100 - margin) * 100.

    margin must be below 100, otherwise ValueError.
    """
    if margin >= 100:
        raise ValueError("margin must be below 100")
    return _pct(margin / (100 - margin) * 100)


def price_from_margin(cost: Decimal, margin: Decimal) -> Decimal:
    """Return the price giving `margin` percent on cost: cost / (1 - margin / 100), in cents."""
    if margin >= 100:
        raise ValueError("margin must be below 100")
    return (cost / (1 - margin / 100)).quantize(CENT, rounding=ROUND_HALF_UP)


def charm_round(price: Decimal) -> Decimal:
    """Raise a price to the next x.99 at or above it (12.30 -> 12.99, 13.00 -> 13.99).

    A price already ending in .99 is unchanged, and prices below 1.00 are
    returned unchanged.
    """
    if price < 1:
        return price
    whole = int(price)
    candidate = Decimal(whole) + Decimal("0.99")
    return candidate if candidate >= price else candidate + 1


def markup_for_cost(cost: Decimal) -> Decimal:
    """Return the band markup for a cost; band limits are inclusive.

    cost must be > 0, otherwise ValueError.
    """
    if cost <= 0:
        raise ValueError("cost must be positive")
    for limit, markup in MARKUP_BANDS:
        if limit is None or cost <= limit:
            return markup
    raise AssertionError("bands must end with None")


class PriceList:
    """Items with a cost and a category; prices are derived, never stored."""

    def __init__(self) -> None:
        self.items: dict[str, tuple[Decimal, str]] = {}
        self.category_markup: dict[str, Decimal] = {}

    def add_item(self, sku: str, cost: Decimal, category: str) -> None:
        """Add an item; the SKU is stripped and upper-cased, the category lower-cased.

        cost must be > 0 and the SKU must be new, otherwise ValueError.
        """
        key = sku.strip().upper()
        if cost <= 0:
            raise ValueError("cost must be positive")
        if key in self.items:
            raise ValueError(f"duplicate sku {key}")
        self.items[key] = (cost, category.strip().lower())

    def set_category_markup(self, category: str, markup: Decimal) -> None:
        """Make every item of the category (case-insensitive) use this markup instead of the bands."""
        self.category_markup[category.strip().lower()] = markup

    def markup_of(self, sku: str) -> Decimal:
        """Return the markup used for an item: its category override, else the band markup."""
        cost, category = self.items[sku.strip().upper()]
        if category in self.category_markup:
            return self.category_markup[category]
        return markup_for_cost(cost)

    def price(self, sku: str, charm: bool = True) -> Decimal:
        """Return cost * (1 + markup / 100) rounded to cents, then charm_round() if charm.

        An unknown SKU raises KeyError.
        """
        cost, _ = self.items[sku.strip().upper()]
        raw = (cost * (1 + self.markup_of(sku) / 100)).quantize(CENT, rounding=ROUND_HALF_UP)
        return charm_round(raw) if charm else raw

    def margin_of(self, sku: str) -> Decimal:
        """Return the margin percent of the charm price: (price - cost) / price * 100."""
        cost, _ = self.items[sku.strip().upper()]
        selling = self.price(sku)
        return _pct((selling - cost) / selling * 100)

    def below_margin(self, target: Decimal) -> list[str]:
        """Return SKUs whose margin_of is strictly below target, sorted A to Z."""
        return sorted(sku for sku in self.items if self.margin_of(sku) < target)

    def apply_cost_increase(self, percent: Decimal, category: str | None = None) -> int:
        """Raise costs by percent (rounded half up to cents) and return how many items changed.

        With a category only that category's items change. percent must be
        > -100, otherwise ValueError.
        """
        if percent <= -100:
            raise ValueError("percent must be above -100")
        wanted = None if category is None else category.strip().lower()
        changed = 0
        for sku, (cost, item_category) in self.items.items():
            if wanted is not None and item_category != wanted:
                continue
            new_cost = (cost * (1 + percent / 100)).quantize(CENT, rounding=ROUND_HALF_UP)
            self.items[sku] = (new_cost, item_category)
            changed += 1
        return changed
