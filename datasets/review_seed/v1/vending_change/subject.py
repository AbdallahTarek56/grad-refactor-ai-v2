"""Vending machine with product slots, a coin box and change making.

Money is handled in integer cents throughout.
"""

from __future__ import annotations

from dataclasses import dataclass

ACCEPTED_COINS = (200, 100, 25, 10, 5)


class VendingError(Exception):
    """Base class for refusals the customer should see."""


class SoldOut(VendingError):
    pass


class InsufficientFunds(VendingError):
    pass


class ExactChangeOnly(VendingError):
    pass


def format_cents(cents: int) -> str:
    """Format cents as dollars with two decimals: 105 -> "$1.05".

    Negative amounts get a leading minus: -50 -> "-$0.50".
    """
    sign = "-" if cents < 0 else ""
    dollars, rest = divmod(abs(cents), 100)
    return f"{sign}${dollars}.{rest:02d}"


def total_value(coins: dict[int, int]) -> int:
    """Return the value in cents of a {denomination: count} mapping.

    An empty mapping is worth 0. Raises ValueError on a negative count.
    """
    total = 0
    for denomination, count in coins.items():
        if count < 0:
            raise ValueError("coin counts cannot be negative")
        total += denomination * count
    return total


def make_change(amount: int, inventory: dict[int, int]) -> dict[int, int] | None:
    """Pick coins worth exactly `amount` from `inventory`, greedily.

    Denominations are tried from largest to smallest, taking as many of each
    as both the remaining amount and the stock allow. Returns a mapping of
    the coins used (denominations with zero coins are left out; amount 0
    gives {}), or None when the greedy pass cannot reach the amount exactly.
    The inventory is not modified. Raises ValueError for a negative amount.
    """
    if amount < 0:
        raise ValueError("amount cannot be negative")
    remaining = amount
    used: dict[int, int] = {}
    for coin in sorted(inventory, reverse=True):
        take = min(inventory[coin], remaining // coin)
        if take > 0:
            used[coin] = take
            remaining -= coin * take
    return used if remaining == 0 else None


@dataclass
class Slot:
    name: str
    price: int
    stock: int


class VendingMachine:
    """Inserted coins go straight into the coin box."""

    def __init__(self, coins: dict[int, int] | None = None) -> None:
        self.coins = {coin: 0 for coin in ACCEPTED_COINS}
        for coin, count in (coins or {}).items():
            if coin not in self.coins:
                raise ValueError(f"unsupported coin {coin}")
            self.coins[coin] += count
        self.slots: dict[str, Slot] = {}
        self.balance = 0
        self.sales: list[str] = []

    def load(self, code: str, name: str, price: int, quantity: int) -> None:
        """Fill slot `code` (stored upper-cased and stripped).

        Loading an existing slot replaces its name and price and adds to its
        stock. Raises ValueError when price is not positive or quantity is
        negative.
        """
        if price <= 0 or quantity < 0:
            raise ValueError("price must be positive and quantity non-negative")
        key = code.strip().upper()
        if key in self.slots:
            current = self.slots[key]
            self.slots[key] = Slot(name, price, current.stock + quantity)
        else:
            self.slots[key] = Slot(name, price, quantity)

    def insert(self, coin: int) -> int:
        """Accept one coin and return the new balance in cents.

        Raises ValueError for a denomination not in ACCEPTED_COINS.
        """
        if coin not in self.coins:
            raise ValueError(f"coin {coin} rejected")
        self.coins[coin] += 1
        self.balance += coin
        return self.balance

    def select(self, code: str) -> tuple[str, dict[int, int]]:
        """Vend the product in `code` and return (name, change coins).

        The code is matched case-insensitively. A balance equal to the
        price is enough. Raises KeyError for an unknown slot, SoldOut when
        stock is 0, InsufficientFunds when the balance is below the price
        and ExactChangeOnly when the change cannot be made; in all those
        cases nothing changes. On success stock drops by one, the change is
        paid from the coin box, the balance returns to 0 and the product
        name is appended to `sales`.
        """
        slot = self.slots[code.strip().upper()]
        if slot.stock == 0:
            raise SoldOut(slot.name)
        if self.balance < slot.price:
            raise InsufficientFunds(format_cents(slot.price - self.balance))
        change = make_change(self.balance - slot.price, self.coins)
        if change is None:
            raise ExactChangeOnly(format_cents(self.balance - slot.price))
        for coin, count in change.items():
            self.coins[coin] -= count
        slot.stock -= 1
        self.balance = 0
        self.sales.append(slot.name)
        return slot.name, change

    def refund(self) -> dict[int, int]:
        """Return the current balance as coins and reset it to 0.

        A zero balance returns {}. Raises ExactChangeOnly (keeping the
        balance) if the coin box cannot pay it out.
        """
        change = make_change(self.balance, self.coins)
        if change is None:
            raise ExactChangeOnly(format_cents(self.balance))
        for coin, count in change.items():
            self.coins[coin] -= count
        self.balance = 0
        return change

    def revenue(self, prices: dict[str, int] | None = None) -> int:
        """Return the cents taken from sales.

        Each sale is priced from `prices` (by product name) when given,
        otherwise from the slot currently holding that product name.
        """
        lookup = prices if prices is not None else {s.name: s.price for s in self.slots.values()}
        return sum(lookup[name] for name in self.sales)
