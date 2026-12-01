"""Currency conversion through a table of rates quoted against one base currency.

A rate tells how many units of a currency one unit of the base buys, so with
base EUR and USD at 1.10, 1 EUR = 1.10 USD. Converting between two non-base
currencies goes through the base: amount * rate(to) / rate(from).
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

MINOR_UNITS = {"JPY": 0, "KRW": 0, "KWD": 3, "BHD": 3}
DEFAULT_MINOR_UNITS = 2


def normalize_code(code: str) -> str:
    """Return an ISO-style currency code: stripped and upper-cased.

    Raises ValueError unless the result is exactly three ASCII letters.
    """
    cleaned = code.strip().upper()
    if len(cleaned) != 3 or not cleaned.isascii() or not cleaned.isalpha():
        raise ValueError(f"bad currency code: {code!r}")
    return cleaned


def minor_units(code: str) -> int:
    """Return the number of decimal places used by the currency (default 2)."""
    return MINOR_UNITS.get(normalize_code(code), DEFAULT_MINOR_UNITS)


def round_to_currency(amount: Decimal, code: str) -> Decimal:
    """Round amount to the currency's minor units with ROUND_HALF_EVEN (banker's rounding)."""
    exponent = Decimal(1).scaleb(-minor_units(code))
    return amount.quantize(exponent, rounding=ROUND_HALF_EVEN)


def parse_money(text: str) -> tuple[Decimal, str]:
    """Parse '12.50 usd' or 'USD 12.50' into (Decimal('12.50'), 'USD').

    Commas used as thousands separators are removed first. The text must hold
    exactly two whitespace-separated parts, one a currency code and the other
    a number; anything else raises ValueError.
    """
    parts = text.replace(",", "").split()
    if len(parts) != 2:
        raise ValueError(f"expected amount and code: {text!r}")
    first, second = parts
    if first.isalpha():
        code_text, number_text = first, second
    else:
        code_text, number_text = second, first
    try:
        amount = Decimal(number_text)
    except InvalidOperation:
        raise ValueError(f"bad amount in {text!r}") from None
    return amount, normalize_code(code_text)


class RateTable:
    """Exchange rates keyed by currency code, all relative to one base currency."""

    def __init__(self, base: str) -> None:
        self.base = normalize_code(base)
        self._rates: dict[str, Decimal] = {self.base: Decimal(1)}
        self.updates = 0

    def set_rate(self, code: str, units_per_base: Decimal | str) -> Decimal | None:
        """Set how many units of code one base unit buys; return the old rate or None.

        The rate must be strictly positive (ValueError otherwise). Setting the
        base currency itself raises ValueError. Each successful call adds one
        to self.updates.
        """
        key = normalize_code(code)
        if key == self.base:
            raise ValueError("the base rate is fixed at 1")
        rate = Decimal(units_per_base)
        if rate <= 0:
            raise ValueError("rate must be positive")
        previous = self._rates.get(key)
        self._rates[key] = rate
        self.updates += 1
        return previous

    def rate(self, code: str) -> Decimal:
        """Return the stored rate for code (case-insensitive); KeyError if unknown."""
        key = normalize_code(code)
        if key not in self._rates:
            raise KeyError(key)
        return self._rates[key]

    def cross_rate(self, from_code: str, to_code: str) -> Decimal:
        """Return how many units of to_code one unit of from_code buys, unrounded."""
        return self.rate(to_code) / self.rate(from_code)

    def convert(
        self,
        amount: Decimal,
        from_code: str,
        to_code: str,
        fee_percent: Decimal | str = "0",
    ) -> Decimal:
        """Convert amount and deduct a percentage fee from the converted value.

        The value is amount * rate(to) / rate(from) * (1 - fee/100), rounded
        once to the target currency with round_to_currency. amount must be
        >= 0 and fee_percent must be within 0..100 inclusive, otherwise
        ValueError. Unknown codes raise KeyError.
        """
        if amount < 0:
            raise ValueError("amount cannot be negative")
        fee = Decimal(fee_percent)
        if fee < 0 or fee > 100:
            raise ValueError("fee must be between 0 and 100")
        raw = amount * self.rate(to_code) / self.rate(from_code)
        raw = raw * (Decimal(100) - fee) / Decimal(100)
        return round_to_currency(raw, to_code)

    def currencies(self) -> list[str]:
        """Return the known codes: the base first, then the others alphabetically."""
        others = sorted(code for code in self._rates if code != self.base)
        return [self.base] + others


def convert_all(table: RateTable, amounts: list[tuple[Decimal, str]], to_code: str) -> Decimal:
    """Convert every (amount, code) pair to to_code and return the total.

    The pairs are converted without rounding, summed, and the sum is rounded
    once with round_to_currency. An empty list gives zero in the target
    currency's minor units. Negative amounts raise ValueError.
    """
    total = Decimal(0)
    for amount, code in amounts:
        if amount < 0:
            raise ValueError("amount cannot be negative")
        total += amount * table.rate(to_code) / table.rate(code)
    return round_to_currency(total, to_code)


def rate_change_percent(old: Decimal, new: Decimal) -> Decimal:
    """Return the change from old to new in percent, rounded to 2 places half up.

    Raises ValueError when old is not strictly positive.
    """
    if old <= 0:
        raise ValueError("old rate must be positive")
    change = (new - old) / old * 100
    return change.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
