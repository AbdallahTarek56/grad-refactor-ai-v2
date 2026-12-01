"""Stock portfolio tracked with the average cost method.

Buying adds quantity * price + fee to a position's total cost. Selling
removes the same share of the total cost as the share of quantity sold, and
the realized gain is proceeds minus fee minus that cost. Gains are rounded
half up to cents; average costs to four decimal places.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def normalize_symbol(symbol: str) -> str:
    """Return the ticker stripped and upper-cased.

    It must be 1 to 6 characters made of letters and dots ('brk.b' ->
    'BRK.B'), otherwise ValueError.
    """
    cleaned = symbol.strip().upper()
    if not 1 <= len(cleaned) <= 6 or not all(ch.isalpha() or ch == "." for ch in cleaned):
        raise ValueError(f"bad symbol {symbol!r}")
    return cleaned


@dataclass
class Position:
    quantity: int
    total_cost: Decimal

    def average_cost(self) -> Decimal:
        """Return total_cost / quantity rounded half up to 4 places; 0 when quantity is 0."""
        if self.quantity == 0:
            return Decimal("0")
        return (self.total_cost / self.quantity).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


class Portfolio:
    """Positions keyed by symbol plus the running realized gain."""

    def __init__(self) -> None:
        self.positions: dict[str, Position] = {}
        self.realized = Decimal("0.00")
        self.trades = 0

    def buy(self, symbol: str, quantity: int, price: Decimal, fee: Decimal = Decimal("0")) -> Decimal:
        """Buy shares and return the position's new average cost.

        quantity and price must be > 0 and fee >= 0, otherwise ValueError.
        """
        key = normalize_symbol(symbol)
        if quantity <= 0 or price <= 0:
            raise ValueError("quantity and price must be positive")
        if fee < 0:
            raise ValueError("fee cannot be negative")
        position = self.positions.setdefault(key, Position(0, Decimal("0")))
        position.quantity += quantity
        position.total_cost += quantity * price + fee
        self.trades += 1
        return position.average_cost()

    def sell(self, symbol: str, quantity: int, price: Decimal, fee: Decimal = Decimal("0")) -> Decimal:
        """Sell shares and return the realized gain (negative for a loss).

        The cost removed is total_cost * quantity / held, rounded half up to
        cents; selling everything removes the whole remaining cost and drops
        the position. An unknown symbol raises KeyError; quantity must be
        within 1..held and price > 0, fee >= 0, otherwise ValueError. The
        gain is added to self.realized.
        """
        key = normalize_symbol(symbol)
        position = self.positions[key]
        if quantity <= 0 or quantity > position.quantity:
            raise ValueError("cannot sell that many shares")
        if price <= 0 or fee < 0:
            raise ValueError("bad price or fee")
        if quantity == position.quantity:
            removed = position.total_cost
            del self.positions[key]
        else:
            removed = (position.total_cost * quantity / position.quantity).quantize(CENT, rounding=ROUND_HALF_UP)
            position.total_cost -= removed
            position.quantity -= quantity
        gain = (quantity * price - fee - removed).quantize(CENT, rounding=ROUND_HALF_UP)
        self.realized += gain
        self.trades += 1
        return gain

    def split(self, symbol: str, new_shares: int, old_shares: int) -> int:
        """Apply a new_shares-for-old_shares split and return the new quantity.

        The total cost is unchanged. Both numbers must be > 0 and the new
        quantity must be a whole number, otherwise ValueError. An unknown
        symbol raises KeyError.
        """
        position = self.positions[normalize_symbol(symbol)]
        if new_shares <= 0 or old_shares <= 0:
            raise ValueError("split ratio must be positive")
        scaled = position.quantity * new_shares
        if scaled % old_shares:
            raise ValueError("split would leave a fractional share")
        position.quantity = scaled // old_shares
        return position.quantity

    def holdings(self) -> list[tuple[str, int]]:
        """Return (symbol, quantity) for every open position, sorted by symbol."""
        return sorted((symbol, pos.quantity) for symbol, pos in self.positions.items())

    def market_value(self, prices: dict[str, Decimal]) -> Decimal:
        """Return the sum of quantity * price over open positions.

        prices is keyed by upper-case symbol; a missing price raises KeyError.
        Returns Decimal('0') with no positions.
        """
        total = Decimal("0")
        for symbol, position in self.positions.items():
            total += position.quantity * prices[symbol]
        return total

    def unrealized(self, prices: dict[str, Decimal]) -> dict[str, Decimal]:
        """Return {symbol: quantity * price - total_cost} rounded half up to cents, sorted by symbol."""
        result = {}
        for symbol in sorted(self.positions):
            position = self.positions[symbol]
            gain = position.quantity * prices[symbol] - position.total_cost
            result[symbol] = gain.quantize(CENT, rounding=ROUND_HALF_UP)
        return result


def gain_percent(cost: Decimal, value: Decimal) -> Decimal:
    """Return (value - cost) / cost * 100 rounded half up to 2 places.

    Raises ValueError when cost is not positive.
    """
    if cost <= 0:
        raise ValueError("cost must be positive")
    return ((value - cost) / cost * 100).quantize(CENT, rounding=ROUND_HALF_UP)
