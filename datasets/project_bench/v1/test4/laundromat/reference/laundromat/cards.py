"""Prepaid customer cards: top-ups, payments and loyalty points.

Amounts are in euro cents.
"""

from __future__ import annotations

from dataclasses import dataclass

MIN_TOP_UP = 500
MAX_BALANCE = 20000

# (threshold in cents, bonus percent), highest threshold first. A top-up of
# at least the threshold earns that bonus as extra credit.
TOP_UP_BONUS_TIERS: tuple[tuple[int, int], ...] = ((5000, 10), (2000, 5))

CENTS_PER_POINT = 100
FREE_CYCLE_POINTS = 50


class CardError(Exception):
    """A card operation was refused."""


@dataclass
class Card:
    """A customer's prepaid card."""

    card_id: str
    holder: str
    balance: int = 0
    points: int = 0
    blocked: bool = False


def top_up_bonus(amount: int) -> int:
    """Bonus credit earned by a top-up of amount cents.

    A top-up of 20.00 or more earns 5 % extra, one of 50.00 or more earns
    10 % extra. The bonus is rounded down to whole cents.
    """
    for threshold, percent in TOP_UP_BONUS_TIERS:
        if amount >= threshold:
            return amount * percent // 100
    return 0


class CardRegistry:
    """Every card issued by the chain."""

    def __init__(self) -> None:
        self._cards: dict[str, Card] = {}

    def issue(self, card_id: str, holder: str) -> Card:
        """Issue a new, empty card."""
        if card_id in self._cards:
            raise CardError(f"card {card_id} already exists")
        card = Card(card_id=card_id, holder=holder)
        self._cards[card_id] = card
        return card

    def get(self, card_id: str) -> Card:
        """Return a card, raising CardError for an unknown id."""
        try:
            return self._cards[card_id]
        except KeyError:
            raise CardError(f"unknown card {card_id}") from None

    def _usable(self, card_id: str) -> Card:
        card = self.get(card_id)
        if card.blocked:
            raise CardError(f"card {card_id} is blocked")
        return card

    def top_up(self, card_id: str, amount: int) -> int:
        """Load money plus its bonus onto a card and return the new balance.

        Top-ups below MIN_TOP_UP are refused, and so is any top-up that would
        take the balance (bonus included) above MAX_BALANCE.
        """
        card = self._usable(card_id)
        if amount < MIN_TOP_UP:
            raise CardError(f"minimum top-up is {MIN_TOP_UP} cents")
        credit = amount + top_up_bonus(amount)
        if card.balance + credit > MAX_BALANCE:
            raise CardError("top-up would exceed the maximum balance")
        card.balance += credit
        return card.balance

    def pay(self, card_id: str, price: int) -> Card:
        """Pay a cycle from the card and earn one point per whole euro paid."""
        card = self._usable(card_id)
        if price <= 0:
            raise CardError("price must be positive")
        if card.balance < price:
            raise CardError(f"card {card_id} has insufficient balance")
        card.balance -= price
        card.points += price // CENTS_PER_POINT
        return card

    def redeem_free_cycle(self, card_id: str) -> Card:
        """Spend FREE_CYCLE_POINTS points on a free cycle."""
        card = self._usable(card_id)
        if card.points < FREE_CYCLE_POINTS:
            raise CardError(f"card {card_id} has only {card.points} points")
        card.points -= FREE_CYCLE_POINTS
        return card

    def refund(self, card_id: str, amount: int) -> Card:
        """Put the price of a failed cycle back on a card, even a blocked one.

        Points earned on the failed cycle are kept as a goodwill gesture.
        """
        if amount <= 0:
            raise CardError("refund must be positive")
        card = self.get(card_id)
        card.balance += amount
        return card

    def block(self, card_id: str) -> None:
        """Block a lost or stolen card."""
        self.get(card_id).blocked = True
