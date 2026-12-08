"""Three-way matching of a purchase order, goods receipts and a supplier invoice.

An invoice line passes when the billed quantity is covered by both the
quantity received and the quantity ordered, and its unit price is within a
percentage tolerance of the PO price. Item codes are case-insensitive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

DEFAULT_PRICE_TOLERANCE = Decimal("2")


def item_code(code: str) -> str:
    """Return the item code stripped and upper-cased; blank raises ValueError."""
    cleaned = code.strip().upper()
    if not cleaned:
        raise ValueError("blank item code")
    return cleaned


def price_variance_percent(po_price: Decimal, invoice_price: Decimal) -> Decimal:
    """Return |invoice - po| / po * 100, unrounded. po_price must be > 0 (ValueError)."""
    if po_price <= 0:
        raise ValueError("PO price must be positive")
    return abs(invoice_price - po_price) / po_price * 100


@dataclass(frozen=True)
class POLine:
    item: str
    quantity: int
    unit_price: Decimal


@dataclass(frozen=True)
class InvoiceLine:
    item: str
    quantity: int
    unit_price: Decimal


class PurchaseOrder:
    """Ordered lines and the quantities received against them."""

    def __init__(self, number: str) -> None:
        self.number = number.strip()
        self.lines: dict[str, POLine] = {}
        self.received: dict[str, int] = {}

    def add_line(self, item: str, quantity: int, unit_price: Decimal) -> POLine:
        """Add an ordered item and return the line.

        quantity and unit_price must be > 0 and the item must not already be
        on the order, otherwise ValueError.
        """
        code = item_code(item)
        if quantity <= 0 or unit_price <= 0:
            raise ValueError("quantity and price must be positive")
        if code in self.lines:
            raise ValueError(f"{code} is already on the order")
        line = POLine(code, quantity, unit_price)
        self.lines[code] = line
        self.received[code] = 0
        return line

    def receive(self, item: str, quantity: int) -> int:
        """Record a goods receipt and return the total received for the item.

        An item not on the order raises KeyError. quantity must be > 0 and
        the running total may reach but not exceed the ordered quantity,
        otherwise ValueError.
        """
        code = item_code(item)
        line = self.lines[code]
        if quantity <= 0:
            raise ValueError("received quantity must be positive")
        if self.received[code] + quantity > line.quantity:
            raise ValueError("cannot receive more than ordered")
        self.received[code] += quantity
        return self.received[code]

    def outstanding(self) -> dict[str, int]:
        """Return {item: ordered - received} for items not fully received, sorted by item."""
        result = {}
        for code in sorted(self.lines):
            missing = self.lines[code].quantity - self.received[code]
            if missing > 0:
                result[code] = missing
        return result


def match_line(po_line: POLine, received: int, invoice: InvoiceLine, tolerance: Decimal = DEFAULT_PRICE_TOLERANCE) -> list[str]:
    """Return the exception codes for one invoice line, [] when it matches.

    Codes, in this order: 'QTY_OVER_RECEIVED' when billed > received,
    'QTY_OVER_ORDERED' when billed > ordered, 'PRICE_VARIANCE' when the
    price variance percent is strictly above tolerance (exactly the
    tolerance is accepted).
    """
    problems = []
    if invoice.quantity > received:
        problems.append("QTY_OVER_RECEIVED")
    if invoice.quantity > po_line.quantity:
        problems.append("QTY_OVER_ORDERED")
    if price_variance_percent(po_line.unit_price, invoice.unit_price) > tolerance:
        problems.append("PRICE_VARIANCE")
    return problems


@dataclass
class MatchResult:
    exceptions: dict[str, list[str]] = field(default_factory=dict)
    amount_approved: Decimal = Decimal("0.00")
    variance_total: Decimal = Decimal("0.00")

    def approved(self) -> bool:
        """Return True when every line matched (an empty invoice is not approved)."""
        return bool(self.exceptions) and all(not codes for codes in self.exceptions.values())


def three_way_match(
    po: PurchaseOrder, invoice_lines: list[InvoiceLine], tolerance: Decimal = DEFAULT_PRICE_TOLERANCE
) -> MatchResult:
    """Match every invoice line against the order and its receipts.

    exceptions maps each invoiced item (sorted) to its codes; items not on
    the order get ['NOT_ON_PO']. amount_approved sums quantity * invoice
    price over matching lines; variance_total sums (invoice price - PO
    price) * quantity over lines on the order, signed. Both are rounded half
    up to cents. An item appearing twice on the invoice raises ValueError.
    """
    result = MatchResult()
    seen: set[str] = set()
    approved = Decimal("0")
    variance = Decimal("0")
    for line in invoice_lines:
        code = item_code(line.item)
        if code in seen:
            raise ValueError(f"{code} appears twice on the invoice")
        seen.add(code)
        po_line = po.lines.get(code)
        if po_line is None:
            result.exceptions[code] = ["NOT_ON_PO"]
            continue
        codes = match_line(po_line, po.received[code], line, tolerance)
        result.exceptions[code] = codes
        variance += (line.unit_price - po_line.unit_price) * line.quantity
        if not codes:
            approved += line.unit_price * line.quantity
    result.exceptions = dict(sorted(result.exceptions.items()))
    result.amount_approved = approved.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    result.variance_total = variance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return result
