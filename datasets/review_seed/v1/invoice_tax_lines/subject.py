"""Invoice lines with tax computed and rounded per line.

Money is handled with Decimal and rounded to cents with ROUND_HALF_UP.
Tax is rounded on every line separately and the invoice tax is the sum of
the rounded line taxes, which is how most invoicing systems print it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
HUNDRED = Decimal("100")
ZERO = Decimal("0.00")

DEFAULT_RATES = {"STD": Decimal("20"), "RED": Decimal("5"), "ZERO": Decimal("0")}


def to_money(value: int | str | Decimal) -> Decimal:
    """Return value as a Decimal rounded to cents with ROUND_HALF_UP.

    Accepts int, str or Decimal; surrounding spaces in a string are ignored.
    A float raises TypeError (floats cannot hold cents exactly). A string
    that is not a number raises ValueError.
    """
    if isinstance(value, float):
        raise TypeError("money must be int, str or Decimal, not float")
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f"not a number: {value!r}") from None
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def normalize_tax_code(code: str) -> str:
    """Return the tax code stripped of surrounding spaces and upper-cased.

    Raises ValueError if nothing is left after stripping.
    """
    cleaned = code.strip().upper()
    if not cleaned:
        raise ValueError("empty tax code")
    return cleaned


@dataclass
class InvoiceLine:
    description: str
    quantity: int
    unit_price: Decimal
    tax_code: str
    discount_percent: Decimal = Decimal("0")

    def net_amount(self) -> Decimal:
        """Return quantity * unit_price less the line discount, in cents.

        The discount is a percentage of the undiscounted amount. The result is
        rounded once, to cents with ROUND_HALF_UP.
        """
        gross = self.unit_price * self.quantity
        discount = gross * self.discount_percent / HUNDRED
        return to_money(gross - discount)

    def tax_amount(self, rate_percent: Decimal) -> Decimal:
        """Return the tax on this line's net amount, rounded to cents half up."""
        return to_money(self.net_amount() * rate_percent / HUNDRED)


class Invoice:
    """A list of invoice lines priced against a table of tax rates in percent."""

    def __init__(self, rates: dict[str, Decimal] | None = None) -> None:
        source = DEFAULT_RATES if rates is None else rates
        self.rates = {normalize_tax_code(k): Decimal(v) for k, v in source.items()}
        self.lines: list[InvoiceLine] = []

    def add_line(
        self,
        description: str,
        quantity: int,
        unit_price: int | str | Decimal,
        tax_code: str = "STD",
        discount_percent: int | str | Decimal = "0",
    ) -> int:
        """Add a line and return its 0-based index.

        quantity must be >= 1 and unit_price must be >= 0, otherwise
        ValueError. discount_percent must lie in 0..100 inclusive, otherwise
        ValueError. The tax code is normalized with normalize_tax_code and must
        exist in the rate table, otherwise KeyError. The description is stored
        stripped of surrounding spaces.
        """
        if quantity < 1:
            raise ValueError("quantity must be at least 1")
        price = to_money(unit_price)
        if price < 0:
            raise ValueError("unit price cannot be negative")
        discount = Decimal(str(discount_percent))
        if discount < 0 or discount > HUNDRED:
            raise ValueError("discount must be between 0 and 100")
        code = normalize_tax_code(tax_code)
        if code not in self.rates:
            raise KeyError(code)
        self.lines.append(InvoiceLine(description.strip(), quantity, price, code, discount))
        return len(self.lines) - 1

    def remove_line(self, index: int) -> InvoiceLine:
        """Remove and return the line at index.

        Raises IndexError when index is negative or >= the number of lines
        (negative indexes are not counted from the end).
        """
        if index < 0 or index >= len(self.lines):
            raise IndexError(index)
        return self.lines.pop(index)

    def _line_tax(self, line: InvoiceLine) -> Decimal:
        return line.tax_amount(self.rates[line.tax_code])

    def subtotal(self) -> Decimal:
        """Return the sum of the line net amounts; Decimal('0.00') with no lines."""
        total = ZERO
        for line in self.lines:
            total += line.net_amount()
        return total

    def total_tax(self) -> Decimal:
        """Return the sum of the per-line rounded taxes; Decimal('0.00') with no lines."""
        total = ZERO
        for line in self.lines:
            total += self._line_tax(line)
        return total

    def total(self) -> Decimal:
        """Return subtotal() + total_tax()."""
        return self.subtotal() + self.total_tax()

    def tax_breakdown(self) -> dict[str, Decimal]:
        """Return {tax code: summed per-line tax} for the codes used on the invoice.

        Keys come in alphabetical order. Codes without lines are left out; a
        used code whose tax is zero is included with Decimal('0.00').
        """
        sums: dict[str, Decimal] = {}
        for line in self.lines:
            sums[line.tax_code] = sums.get(line.tax_code, ZERO) + self._line_tax(line)
        return {code: sums[code] for code in sorted(sums)}

    def lines_above(self, threshold: int | str | Decimal) -> list[str]:
        """Return descriptions of lines whose net + tax is strictly above threshold.

        The order is the order the lines were added. Empty list if none match.
        """
        limit = to_money(threshold)
        result = []
        for line in self.lines:
            if line.net_amount() + self._line_tax(line) > limit:
                result.append(line.description)
        return result


def rounding_drift(invoice: Invoice) -> Decimal:
    """Return the per-line tax total minus the tax rounded once per tax code.

    For each code the net amounts are summed and the tax on that sum is
    rounded half up once. A positive result means per-line rounding charged
    more. Returns Decimal('0.00') for an empty invoice.
    """
    nets: dict[str, Decimal] = {}
    for line in invoice.lines:
        nets[line.tax_code] = nets.get(line.tax_code, ZERO) + line.net_amount()
    once = ZERO
    for code, net in nets.items():
        once += to_money(net * invoice.rates[code] / HUNDRED)
    return invoice.total_tax() - once
