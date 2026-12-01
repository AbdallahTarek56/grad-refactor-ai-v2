"""Lottery tickets with five main numbers and a bonus ball, prize tiers and payouts.

Money is integer cents. Tiers 1-4 share a percentage of the prize pool
between their winners; tiers 5-9 pay fixed amounts.
"""

from __future__ import annotations

from dataclasses import dataclass

MAIN_COUNT = 5
MAIN_MAX = 50
BONUS_MAX = 10
# tier, main numbers matched, bonus ball required
TIERS = [
    (1, 5, True),
    (2, 5, False),
    (3, 4, True),
    (4, 4, False),
    (5, 3, True),
    (6, 3, False),
    (7, 2, True),
    (8, 2, False),
    (9, 1, True),
]
POOL_PERCENT = {1: 50, 2: 15, 3: 10, 4: 5}
FIXED_PRIZES = {5: 5000, 6: 1500, 7: 1000, 8: 500, 9: 300}


@dataclass(frozen=True)
class Ticket:
    main: tuple[int, ...]
    bonus: int

    def __post_init__(self) -> None:
        if len(self.main) != MAIN_COUNT or len(set(self.main)) != MAIN_COUNT:
            raise ValueError("pick five different main numbers")
        for number in self.main:
            if not 1 <= number <= MAIN_MAX:
                raise ValueError(f"main numbers are 1-{MAIN_MAX}")
        if not 1 <= self.bonus <= BONUS_MAX:
            raise ValueError(f"the bonus ball is 1-{BONUS_MAX}")
        object.__setattr__(self, "main", tuple(sorted(self.main)))


def parse_ticket(text: str) -> Ticket:
    """Parse "5 12 23 34 45 + 7" (commas also separate numbers).

    The main numbers are stored sorted ascending. Raises ValueError when
    there is not exactly one "+", a value is not an integer, or the
    numbers break the Ticket rules.
    """
    if text.count("+") != 1:
        raise ValueError("use one '+' before the bonus ball")
    main_text, bonus_text = text.split("+")
    try:
        main = tuple(int(part) for part in main_text.replace(",", " ").split())
        bonus = int(bonus_text.strip())
    except ValueError:
        raise ValueError(f"bad ticket {text!r}") from None
    return Ticket(main, bonus)


def match_counts(ticket: Ticket, draw: Ticket) -> tuple[int, bool]:
    """(how many main numbers match, whether the bonus ball matches).

    Only main numbers are compared with main numbers, so a ticket's bonus
    equal to one of the drawn main numbers does not count.
    """
    matched = len(set(ticket.main) & set(draw.main))
    return matched, ticket.bonus == draw.bonus


def prize_tier(main_matches: int, bonus_match: bool) -> int | None:
    """Best tier for a result, or None for no prize.

    Tiers are checked from 1 down; a tier needing the bonus requires
    bonus_match, the others accept either. So 5 + bonus is tier 1, 5 alone
    tier 2, ... 2 alone tier 8, 1 + bonus tier 9.
    """
    for tier, needed, needs_bonus in TIERS:
        if main_matches == needed and (bonus_match or not needs_bonus):
            return tier
    return None


class DrawResult:
    """Settles every ticket for one draw."""

    def __init__(self, draw: Ticket, pool: int, rollover_in: int = 0) -> None:
        if pool < 0 or rollover_in < 0:
            raise ValueError("amounts cannot be negative")
        self.draw = draw
        self.pool = pool
        self.rollover_in = rollover_in
        self.rollover_out = 0
        self.winners: dict[int, int] = {}

    def tier_fund(self, tier: int) -> int:
        """Cents set aside for a shared tier: pool * percent // 100, plus the
        incoming rollover for tier 1. Fixed tiers return 0."""
        if tier not in POOL_PERCENT:
            return 0
        fund = self.pool * POOL_PERCENT[tier] // 100
        if tier == 1:
            fund += self.rollover_in
        return fund

    def settle(self, tickets: list[Ticket]) -> list[int]:
        """Return the prize in cents for each ticket, in the same order.

        `winners` is filled with the number of winning tickets per tier.
        A shared tier's fund is split evenly and rounded down; the leftover
        cents and the whole fund of any shared tier without winners go to
        `rollover_out`. Fixed tiers always pay their fixed amount.
        """
        tiers = [prize_tier(*match_counts(t, self.draw)) for t in tickets]
        self.winners = {}
        for tier in tiers:
            if tier is not None:
                self.winners[tier] = self.winners.get(tier, 0) + 1
        share: dict[int, int] = {}
        self.rollover_out = 0
        for tier in POOL_PERCENT:
            fund = self.tier_fund(tier)
            count = self.winners.get(tier, 0)
            if count == 0:
                self.rollover_out += fund
                continue
            share[tier] = fund // count
            self.rollover_out += fund - share[tier] * count
        prizes = []
        for tier in tiers:
            if tier is None:
                prizes.append(0)
            elif tier in share:
                prizes.append(share[tier])
            else:
                prizes.append(FIXED_PRIZES[tier])
        return prizes

    def total_paid(self, tickets: list[Ticket]) -> int:
        """Sum of settle(tickets)."""
        return sum(self.settle(tickets))
