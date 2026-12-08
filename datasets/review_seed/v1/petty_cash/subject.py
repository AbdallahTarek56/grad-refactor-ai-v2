"""Petty cash float run on the imprest system.

The box starts with a fixed float. Every payment needs a voucher; when the
box is replenished it is topped up by exactly the total of the vouchers,
bringing it back to the float. Amounts are integer cents.
"""

from __future__ import annotations

from dataclasses import dataclass

DENOMINATIONS = (5000, 2000, 1000, 500, 200, 100, 50, 20, 10, 5, 1)
SINGLE_PAYMENT_LIMIT = 5000


def count_cash(counts: dict[int, int]) -> int:
    """Return the total in cents of a cash count {denomination: number of pieces}.

    An unknown denomination or a negative count raises ValueError. An empty
    count is 0.
    """
    total = 0
    for denomination, pieces in counts.items():
        if denomination not in DENOMINATIONS:
            raise ValueError(f"unknown denomination {denomination}")
        if pieces < 0:
            raise ValueError("count cannot be negative")
        total += denomination * pieces
    return total


def make_change(amount: int, available: dict[int, int] | None = None) -> dict[int, int]:
    """Return {denomination: pieces} paying amount, largest denominations first.

    Greedy: each denomination is used as many times as fits, limited by
    `available` when it is given (missing denominations count as 0 there).
    Only denominations actually used appear, in descending order. Raises
    ValueError for a negative amount or when the amount cannot be paid exactly.
    """
    if amount < 0:
        raise ValueError("amount cannot be negative")
    left = amount
    result: dict[int, int] = {}
    for denomination in DENOMINATIONS:
        pieces = left // denomination
        if available is not None:
            pieces = min(pieces, available.get(denomination, 0))
        if pieces:
            result[denomination] = pieces
            left -= pieces * denomination
    if left:
        raise ValueError("cannot make exact change")
    return result


@dataclass(frozen=True)
class Voucher:
    number: str
    amount: int
    category: str
    description: str


class PettyCash:
    """A petty cash box with a fixed float and its open vouchers."""

    def __init__(self, float_cents: int, custodian: str) -> None:
        if float_cents <= 0:
            raise ValueError("float must be positive")
        self.float_cents = float_cents
        self.custodian = custodian.strip()
        self.cash_on_hand = float_cents
        self.vouchers: list[Voucher] = []
        self.archived: list[Voucher] = []
        self.replenish_count = 0

    def pay(self, number: str, amount: int, category: str, description: str = "") -> int:
        """Pay out cash against a voucher and return the cash left in the box.

        amount must be within 1..SINGLE_PAYMENT_LIMIT inclusive and no more
        than the cash on hand; the voucher number (stripped, upper-cased)
        must not have been used before, even in archived vouchers. Any
        violation raises ValueError. The category is stored lower-cased.
        """
        key = number.strip().upper()
        if amount < 1 or amount > SINGLE_PAYMENT_LIMIT:
            raise ValueError("amount outside the single payment limit")
        if amount > self.cash_on_hand:
            raise ValueError("not enough cash in the box")
        if any(v.number == key for v in self.vouchers + self.archived):
            raise ValueError(f"voucher {key} already used")
        self.vouchers.append(Voucher(key, amount, category.strip().lower(), description.strip()))
        self.cash_on_hand -= amount
        return self.cash_on_hand

    def spent_by_category(self) -> list[tuple[str, int]]:
        """Return (category, total) over open vouchers, largest total first, ties by name A-Z."""
        totals: dict[str, int] = {}
        for voucher in self.vouchers:
            totals[voucher.category] = totals.get(voucher.category, 0) + voucher.amount
        return sorted(totals.items(), key=lambda item: (-item[1], item[0]))

    def top_up_amount(self) -> int:
        """Return the cash needed to bring the box back to the float."""
        return self.float_cents - self.cash_on_hand

    def needs_top_up(self, threshold_percent: int = 25) -> bool:
        """Return True when cash on hand is strictly below threshold_percent of the float."""
        return self.cash_on_hand * 100 < self.float_cents * threshold_percent

    def reconcile(self, counted: int) -> int:
        """Return counted minus expected cash: positive is an overage, negative a shortage."""
        return counted - self.cash_on_hand

    def replenish(self) -> int:
        """Top the box up to the float and return the amount added.

        Open vouchers move to self.archived (in order) and replenish_count
        goes up by one, even when nothing was spent.
        """
        amount = self.top_up_amount()
        self.archived.extend(self.vouchers)
        self.vouchers = []
        self.cash_on_hand = self.float_cents
        self.replenish_count += 1
        return amount
