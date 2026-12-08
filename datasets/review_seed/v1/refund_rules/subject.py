"""Refund eligibility rules for returned order lines.

Rules are checked in a fixed order and the first one that applies decides:
not delivered, defective, non-refundable category, final sale, refund
window, store-credit window, and finally denial. Day counts start at the
delivery date and both window limits are inclusive.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

RETURN_WINDOW_DAYS = 30
STORE_CREDIT_WINDOW_DAYS = 60
RESTOCKING_PERCENT = Decimal("15")
RESTOCK_CATEGORIES = frozenset({"electronics", "appliances"})
NON_REFUNDABLE = frozenset({"gift card", "perishable", "digital"})
OUTCOMES = ("refund", "store_credit", "denied")


def normalize_category(category: str) -> str:
    """Lower-case a category, turn '-' and '_' into spaces and collapse runs of spaces.

    'Gift-Card' and '  gift   card ' both become 'gift card'.
    """
    cleaned = category.replace("-", " ").replace("_", " ").lower()
    return " ".join(cleaned.split())


@dataclass(frozen=True)
class Purchase:
    order_id: str
    category: str
    unit_price: Decimal
    quantity: int
    purchased_on: date
    delivered_on: date | None = None
    final_sale: bool = False


@dataclass(frozen=True)
class Decision:
    outcome: str
    amount: Decimal
    reason: str


def returned_value(purchase: Purchase, quantity: int, opened: bool) -> Decimal:
    """Return unit_price * quantity, less RESTOCKING_PERCENT when an opened item is in RESTOCK_CATEGORIES.

    Rounded half up to cents.
    """
    value = purchase.unit_price * quantity
    if opened and normalize_category(purchase.category) in RESTOCK_CATEGORIES:
        value = value * (100 - RESTOCKING_PERCENT) / 100
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def days_since_delivery(purchase: Purchase, today: date) -> int:
    """Return the days from delivery to today.

    Raises ValueError when the purchase has not been delivered or today is
    before the delivery date.
    """
    if purchase.delivered_on is None:
        raise ValueError("not delivered yet")
    if today < purchase.delivered_on:
        raise ValueError("today is before delivery")
    return (today - purchase.delivered_on).days


def evaluate(purchase: Purchase, today: date, quantity: int, opened: bool = False, defective: bool = False) -> Decision:
    """Decide what the customer gets back for returning `quantity` units.

    quantity must be within 1..purchase.quantity, otherwise ValueError.
    Undelivered lines are refunded in full ('not delivered'). Defective
    items within STORE_CREDIT_WINDOW_DAYS are refunded in full
    ('defective'). Non-refundable categories are 'denied' with reason
    'non-refundable category', then final-sale lines with 'final sale'.
    Within RETURN_WINDOW_DAYS the outcome is 'refund' of returned_value
    (reason 'restocking fee' when the fee was taken, else 'within window');
    within STORE_CREDIT_WINDOW_DAYS it is 'store_credit' of returned_value;
    later it is 'denied' with reason 'window closed'.
    """
    if quantity < 1 or quantity > purchase.quantity:
        raise ValueError("bad return quantity")
    full = (purchase.unit_price * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if purchase.delivered_on is None:
        return Decision("refund", full, "not delivered")
    days = days_since_delivery(purchase, today)
    if defective and days <= STORE_CREDIT_WINDOW_DAYS:
        return Decision("refund", full, "defective")
    if normalize_category(purchase.category) in NON_REFUNDABLE:
        return Decision("denied", Decimal("0.00"), "non-refundable category")
    if purchase.final_sale:
        return Decision("denied", Decimal("0.00"), "final sale")
    value = returned_value(purchase, quantity, opened)
    if days <= RETURN_WINDOW_DAYS:
        reason = "restocking fee" if value < full else "within window"
        return Decision("refund", value, reason)
    if days <= STORE_CREDIT_WINDOW_DAYS:
        return Decision("store_credit", value, "store credit")
    return Decision("denied", Decimal("0.00"), "window closed")


def summarize(decisions: list[Decision]) -> dict[str, Decimal]:
    """Return the total amount per outcome, always with all three OUTCOMES in that order.

    Outcomes with no decisions total Decimal('0.00').
    """
    totals = {outcome: Decimal("0.00") for outcome in OUTCOMES}
    for decision in decisions:
        totals[decision.outcome] += decision.amount
    return totals


def denial_reasons(decisions: list[Decision]) -> list[tuple[str, int]]:
    """Return (reason, count) for denied decisions, most frequent first, ties A to Z."""
    counts: dict[str, int] = {}
    for decision in decisions:
        if decision.outcome == "denied":
            counts[decision.reason] = counts.get(decision.reason, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))
