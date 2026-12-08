"""Sales of the current business day and the daily takings reports.

Amounts are in euro cents.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime

from laundromat import pricing
from laundromat.cards import CardRegistry
from laundromat.machines import Fleet, MachineKind, MachineState

logger = logging.getLogger(__name__)

CARD = "card"
COINS = "coins"


@dataclass(frozen=True)
class Sale:
    """One paid cycle."""

    machine_id: str
    store: str
    kind: MachineKind
    method: str
    amount: int
    at: datetime
    card_id: str | None = None


@dataclass(frozen=True)
class DaySummary:
    """The totals of one closed business day."""

    day: date
    cycles: int
    card_total: int
    coin_total: int
    refunds: int

    @property
    def net(self) -> int:
        """What the chain keeps: card and coin takings minus refunds."""
        return self.card_total + self.coin_total - self.refunds


def euros(cents: int) -> str:
    """Format a non-negative amount of cents as euros, e.g. 1250 -> '12.50'."""
    return f"{cents // 100}.{cents % 100:02d}"


class Till:
    """Records the sales of one business day for the whole chain."""

    def __init__(self, fleet: Fleet, cards: CardRegistry, day: date) -> None:
        self.fleet = fleet
        self.cards = cards
        self.day = day
        self._sales: list[Sale] = []
        self._refunded: list[Sale] = []

    @property
    def sales(self) -> list[Sale]:
        """The day's sales so far, in the order they were made."""
        return list(self._sales)

    def sell_wash(self, machine_id: str, program: str, at: datetime, card_id: str | None = None) -> Sale:
        """Sell a wash on a machine and start it. Without card_id it is paid in coins."""
        machine = self.fleet.get(machine_id)
        price = pricing.wash_price(program, machine.capacity_kg, at)
        return self._sell(machine_id, price, at, card_id)

    def sell_drying(self, machine_id: str, minutes: int, at: datetime, card_id: str | None = None) -> Sale:
        """Sell a drying session on a machine and start it."""
        price = pricing.dryer_price(minutes, at)
        return self._sell(machine_id, price, at, card_id)

    def _sell(self, machine_id: str, price: int, at: datetime, card_id: str | None) -> Sale:
        machine = self.fleet.get(machine_id)
        if machine.state is not MachineState.IDLE:
            raise RuntimeError(f"machine {machine_id} is not available")
        method = COINS
        if card_id is not None:
            self._charge_card(card_id, machine_id, price)
            method = CARD
        machine.start()
        sale = Sale(machine_id, machine.store, machine.kind, method, price, at, card_id)
        self._sales.append(sale)
        return sale

    def _charge_card(self, card_id: str, machine_id: str, price: int) -> None:
        try:
            self.cards.pay(card_id, price)
        except Exception:
            logger.exception("card %s refused on machine %s", card_id, machine_id)
            raise

    def refund(self, sale: Sale) -> None:
        """Refund a failed cycle of today, once.

        Card sales go back on the card; coin sales are paid out by the
        attendant. Either way the amount counts as a refund for the day.
        """
        if sale not in self._sales:
            raise ValueError("sale is not part of the current day")
        if sale in self._refunded:
            raise ValueError("sale was already refunded")
        if sale.card_id is not None:
            self.cards.refund(sale.card_id, sale.amount)
        self._refunded.append(sale)

    def close_day(self, next_day: date) -> DaySummary:
        """Summarise the current day and start next_day with an empty till."""
        summary = DaySummary(
            day=self.day,
            cycles=len(self._sales),
            card_total=sum(sale.amount for sale in self._sales if sale.method == CARD),
            coin_total=sum(sale.amount for sale in self._sales if sale.method == COINS),
            refunds=sum(sale.amount for sale in self._refunded),
        )
        self.day = next_day
        self._sales = []
        self._refunded = []
        return summary


def store_report(sales: list[Sale]) -> list[str]:
    """One line per store with its cycles, card and coin takings and average ticket.

    Stores are listed alphabetically; the average is rounded down to whole cents.
    """
    totals: dict[str, list[int]] = {}
    for sale in sales:
        row = totals.setdefault(sale.store, [0, 0, 0])
        row[0] += 1
        if sale.method == CARD:
            row[1] += sale.amount
        else:
            row[2] += sale.amount
    lines = []
    for store in sorted(totals):
        cycles, card, coins = totals[store]
        average = (card + coins) // cycles
        lines.append(f"{store:<12} {cycles:>4} cycles  card {euros(card):>8}  coins {euros(coins):>8}  avg {euros(average)}")
    return lines


def machine_kind_report(sales: list[Sale]) -> list[str]:
    """One line per machine kind with its cycles, card and coin takings and average ticket.

    Kinds are listed alphabetically; the average is rounded down to whole cents.
    """
    totals: dict[str, list[int]] = {}
    for sale in sales:
        row = totals.setdefault(sale.kind.value, [0, 0, 0])
        row[0] += 1
        if sale.method == CARD:
            row[1] += sale.amount
        else:
            row[2] += sale.amount
    lines = []
    for kind in sorted(totals):
        cycles, card, coins = totals[kind]
        average = (card + coins) // cycles
        lines.append(f"{kind:<12} {cycles:>4} cycles  card {euros(card):>8}  coins {euros(coins):>8}  avg {euros(average)}")
    return lines
