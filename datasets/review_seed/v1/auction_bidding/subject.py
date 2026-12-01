"""Timed auction with proxy (maximum) bids, minimum increments and a reserve price.

Every bid states the most the bidder will pay. The visible price is the
lowest amount that keeps the leader ahead: one increment above the
runner-up's maximum, never above the leader's own maximum. Amounts are
integer cents and bidder names are compared ignoring case and spaces.
"""

from __future__ import annotations

from datetime import datetime

# (price strictly below this bound, increment); None closes the table.
INCREMENTS: list[tuple[int | None, int]] = [
    (100, 5),
    (500, 25),
    (2500, 50),
    (10000, 100),
    (None, 250),
]


def min_increment(price: int) -> int:
    """Return the bid increment for a price: the first band whose bound is above it.

    A price equal to a bound belongs to the next band (499 -> 25, 500 -> 50).
    Negative prices raise ValueError.
    """
    if price < 0:
        raise ValueError("price cannot be negative")
    for bound, step in INCREMENTS:
        if bound is None or price < bound:
            return step
    raise AssertionError("table must end with None")


def bidder_key(name: str) -> str:
    """Return the name stripped and case-folded; blank names raise ValueError."""
    key = name.strip().casefold()
    if not key:
        raise ValueError("blank bidder name")
    return key


class Auction:
    """One lot with a start price, an optional reserve and a closing time."""

    def __init__(self, item: str, start_price: int, ends_at: datetime, reserve: int | None = None) -> None:
        if start_price <= 0:
            raise ValueError("start price must be positive")
        self.item = item
        self.start_price = start_price
        self.ends_at = ends_at
        self.reserve = reserve
        self.leader: str | None = None
        self.leader_max = 0
        self.price = 0
        self.closed = False
        self.bids: list[tuple[str, int, datetime]] = []

    def next_minimum(self) -> int:
        """Return the smallest acceptable bid: the start price before any bid, else price + min_increment(price)."""
        if self.leader is None:
            return self.start_price
        return self.price + min_increment(self.price)

    def place_bid(self, bidder: str, max_amount: int, at: datetime) -> int:
        """Record a maximum bid and return the visible price afterwards.

        Raises RuntimeError when the auction is closed or `at` is not
        strictly before ends_at. A new challenger must bid at least
        next_minimum() (ValueError). The leader may only raise their own
        maximum (ValueError otherwise) and the price does not move. A
        challenger above the leader's maximum takes the lead at
        min(their max, old leader max + increment); otherwise the leader
        stays (also on a tie) at min(leader max, bid + increment). When the
        leader's maximum reaches the reserve, the price is lifted to at
        least the reserve.
        """
        if self.closed or at >= self.ends_at:
            raise RuntimeError("auction is closed")
        key = bidder_key(bidder)
        if key == self.leader:
            if max_amount <= self.leader_max:
                raise ValueError("a new maximum must be higher than the old one")
            self.leader_max = max_amount
        else:
            if max_amount < self.next_minimum():
                raise ValueError(f"bid must be at least {self.next_minimum()}")
            if self.leader is None:
                self.leader, self.leader_max, self.price = key, max_amount, self.start_price
            elif max_amount > self.leader_max:
                self.price = min(max_amount, self.leader_max + min_increment(self.leader_max))
                self.leader, self.leader_max = key, max_amount
            else:
                self.price = min(self.leader_max, max_amount + min_increment(max_amount))
        if self.reserve is not None and self.leader_max >= self.reserve and self.price < self.reserve:
            self.price = self.reserve
        self.bids.append((key, max_amount, at))
        return self.price

    def reserve_met(self) -> bool:
        """Return True when there is no reserve or the price has reached it."""
        return self.reserve is None or self.price >= self.reserve

    def close(self, at: datetime) -> tuple[str | None, int | None]:
        """Close the auction and return (winner, price).

        Returns (None, None) when there were no bids or the reserve was not
        met. Closing before ends_at raises RuntimeError; closing twice also
        raises RuntimeError.
        """
        if self.closed:
            raise RuntimeError("already closed")
        if at < self.ends_at:
            raise RuntimeError("auction has not ended")
        self.closed = True
        if self.leader is None or not self.reserve_met():
            return None, None
        return self.leader, self.price

    def bidder_summary(self) -> list[tuple[str, int]]:
        """Return (bidder, highest maximum bid) per bidder, highest first, ties by name A to Z."""
        best: dict[str, int] = {}
        for name, amount, _ in self.bids:
            best[name] = max(best.get(name, 0), amount)
        return sorted(best.items(), key=lambda item: (-item[1], item[0]))
