"""VAT return summary built from a ledger of sales and purchases.

Box 1 is VAT due on sales, Box 4 is VAT reclaimed on purchases and Box 5 is
Box 1 minus Box 4. Reverse-charge purchases add their VAT to both Box 1 and
Box 4. Boxes 6 and 7 are net sales and purchases in whole units, with the
pence dropped (truncated toward zero). Credit notes have a negative net.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

ALLOWED_RATES = (Decimal("0"), Decimal("5"), Decimal("20"))
KINDS = ("sale", "purchase")


def vat_amount(net: Decimal, rate: Decimal) -> Decimal:
    """Return net * rate / 100 rounded to cents, halves away from zero (so -0.025 -> -0.03)."""
    return (net * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def quarter_bounds(year: int, quarter: int) -> tuple[date, date]:
    """Return the first and last day (both inclusive) of a calendar quarter 1-4.

    Raises ValueError for any other quarter number.
    """
    if quarter not in (1, 2, 3, 4):
        raise ValueError("quarter must be 1-4")
    first_month = 3 * (quarter - 1) + 1
    start = date(year, first_month, 1)
    if quarter == 4:
        end = date(year, 12, 31)
    else:
        end = date(year, first_month + 3, 1) - timedelta(days=1)
    return start, end


@dataclass(frozen=True)
class Transaction:
    tx_id: str
    day: date
    kind: str
    net: Decimal
    rate: Decimal
    reverse_charge: bool = False

    def vat(self) -> Decimal:
        """Return vat_amount(net, rate) for this transaction."""
        return vat_amount(self.net, self.rate)


@dataclass(frozen=True)
class VatReturn:
    box1: Decimal
    box4: Decimal
    box5: Decimal
    box6: int
    box7: int


class VatLedger:
    """Sales and purchases recorded for VAT purposes."""

    def __init__(self) -> None:
        self.transactions: dict[str, Transaction] = {}

    def add(self, tx_id: str, day: date, kind: str, net: Decimal, rate: Decimal, reverse_charge: bool = False) -> Transaction:
        """Validate and store a transaction, returning it.

        kind is case-insensitive ('sale' or 'purchase'). Raises ValueError
        for a duplicate id, an unknown kind, a rate not in ALLOWED_RATES, a
        net of exactly 0, or reverse_charge on a sale.
        """
        if tx_id in self.transactions:
            raise ValueError(f"duplicate transaction {tx_id}")
        kind_key = kind.strip().lower()
        if kind_key not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        if rate not in ALLOWED_RATES:
            raise ValueError(f"rate {rate} is not allowed")
        if net == 0:
            raise ValueError("net amount cannot be zero")
        if reverse_charge and kind_key != "purchase":
            raise ValueError("reverse charge applies to purchases only")
        tx = Transaction(tx_id, day, kind_key, net, rate, reverse_charge)
        self.transactions[tx_id] = tx
        return tx

    def in_period(self, start: date, end: date) -> list[Transaction]:
        """Return transactions dated start..end inclusive, ordered by date then id."""
        chosen = [tx for tx in self.transactions.values() if start <= tx.day <= end]
        return sorted(chosen, key=lambda tx: (tx.day, tx.tx_id))

    def return_for(self, start: date, end: date) -> VatReturn:
        """Build the VAT return for the period start..end inclusive.

        Empty periods give zero in every box.
        """
        box1 = Decimal("0.00")
        box4 = Decimal("0.00")
        sales_net = Decimal("0")
        purchases_net = Decimal("0")
        for tx in self.in_period(start, end):
            vat = tx.vat()
            if tx.kind == "sale":
                box1 += vat
                sales_net += tx.net
            else:
                box4 += vat
                purchases_net += tx.net
                if tx.reverse_charge:
                    box1 += vat
        box6 = int(sales_net.quantize(Decimal("1"), rounding=ROUND_DOWN))
        box7 = int(purchases_net.quantize(Decimal("1"), rounding=ROUND_DOWN))
        return VatReturn(box1, box4, box1 - box4, box6, box7)

    def sales_by_rate(self, start: date, end: date) -> dict[Decimal, tuple[Decimal, Decimal]]:
        """Return {rate: (net total, VAT total)} for sales in the period, rates ascending.

        Rates without sales in the period are left out.
        """
        totals: dict[Decimal, tuple[Decimal, Decimal]] = {}
        for tx in self.in_period(start, end):
            if tx.kind != "sale":
                continue
            net, vat = totals.get(tx.rate, (Decimal("0"), Decimal("0")))
            totals[tx.rate] = (net + tx.net, vat + tx.vat())
        return dict(sorted(totals.items()))


def settlement(vat_return: VatReturn) -> tuple[str, Decimal]:
    """Return ('payable', box5), ('refund', -box5) or ('nil', Decimal('0.00')) when box5 is 0."""
    if vat_return.box5 > 0:
        return "payable", vat_return.box5
    if vat_return.box5 < 0:
        return "refund", -vat_return.box5
    return "nil", Decimal("0.00")
