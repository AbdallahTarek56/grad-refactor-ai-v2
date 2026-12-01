"""Five-card poker hand parsing, ranking and showdown comparison."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

RANKS = "23456789TJQKA"
SUITS = "CDHS"
VALUES = {rank: index for index, rank in enumerate(RANKS, start=2)}
CATEGORIES = [
    "High Card",
    "One Pair",
    "Two Pair",
    "Three of a Kind",
    "Straight",
    "Flush",
    "Full House",
    "Four of a Kind",
    "Straight Flush",
]

Card = tuple[int, str]


def parse_hand(text: str) -> list[Card]:
    """Parse five space-separated cards such as "AS KD 10h 9c 2d".

    Ranks 2-9, T (or 10), J, Q, K, A and suits C, D, H, S are accepted in
    any case. Returns (value, suit) pairs with values 2-14 (ace high) in
    input order. Raises ValueError for a bad card, a repeated card or a
    count other than five.
    """
    cards: list[Card] = []
    for token in text.split():
        code = token.upper()
        if code.startswith("10"):
            code = "T" + code[2:]
        if len(code) != 2 or code[0] not in VALUES or code[1] not in SUITS:
            raise ValueError(f"bad card {token!r}")
        card = (VALUES[code[0]], code[1])
        if card in cards:
            raise ValueError(f"duplicate card {token!r}")
        cards.append(card)
    if len(cards) != 5:
        raise ValueError("a hand has exactly five cards")
    return cards


def straight_high(values: list[int]) -> int | None:
    """High card of a five-card straight, or None.

    The wheel A-2-3-4-5 counts as a straight with high card 5. Repeated
    values never form a straight.
    """
    distinct = sorted(set(values))
    if len(distinct) != 5:
        return None
    if distinct == [2, 3, 4, 5, 14]:
        return 5
    if distinct[-1] - distinct[0] == 4:
        return distinct[-1]
    return None


@dataclass(frozen=True, order=True)
class HandRank:
    """Comparable rank: higher category wins, then the tiebreak values in order."""

    category: int
    tiebreak: tuple[int, ...]

    @property
    def name(self) -> str:
        if self.category == 8 and self.tiebreak == (14,):
            return "Royal Flush"
        return CATEGORIES[self.category]


def evaluate(cards: list[Card]) -> HandRank:
    """Rank five cards.

    Tiebreak values: for straights only the high card; otherwise card
    values grouped by how often they appear (most frequent first) and by
    value (higher first), e.g. a full house of kings over twos is
    (13, 2) and two pair 9-9-4-4-A is (9, 4, 14).
    """
    values = [value for value, _ in cards]
    flush = len({suit for _, suit in cards}) == 1
    high = straight_high(values)
    counts = Counter(values)
    grouped = sorted(counts.items(), key=lambda item: (-item[1], -item[0]))
    order = tuple(value for value, _ in grouped)
    shape = sorted(counts.values(), reverse=True)
    if high is not None and flush:
        return HandRank(8, (high,))
    if shape == [4, 1]:
        return HandRank(7, order)
    if shape == [3, 2]:
        return HandRank(6, order)
    if flush:
        return HandRank(5, order)
    if high is not None:
        return HandRank(4, (high,))
    if shape == [3, 1, 1]:
        return HandRank(3, order)
    if shape == [2, 2, 1]:
        return HandRank(2, order)
    if shape == [2, 1, 1, 1]:
        return HandRank(1, order)
    return HandRank(0, order)


def describe(text: str) -> str:
    """Category name of a hand given as text, e.g. "Full House"."""
    return evaluate(parse_hand(text)).name


def compare(first: str, second: str) -> int:
    """1 if the first hand wins, -1 if the second wins, 0 for a split pot."""
    a, b = evaluate(parse_hand(first)), evaluate(parse_hand(second))
    if a > b:
        return 1
    if a < b:
        return -1
    return 0


def winners(hands: dict[str, str]) -> list[str]:
    """Names of the players holding the best hand, sorted alphabetically.

    Several names are returned on a tie. Raises ValueError when no hands
    are given or a card appears in more than one hand.
    """
    if not hands:
        raise ValueError("no hands to compare")
    seen: set[Card] = set()
    ranks: dict[str, HandRank] = {}
    for player, text in hands.items():
        cards = parse_hand(text)
        if seen.intersection(cards):
            raise ValueError(f"{player} holds a card already dealt")
        seen.update(cards)
        ranks[player] = evaluate(cards)
    best = max(ranks.values())
    return sorted(player for player, rank in ranks.items() if rank == best)


def category_counts(hands: list[str]) -> dict[str, int]:
    """How many of the given hands fall in each category, by name.

    Only categories that occur are included, ordered from strongest to
    weakest. [] gives {}.
    """
    counter = Counter(evaluate(parse_hand(text)) for text in hands)
    by_name: dict[str, int] = {}
    for rank in sorted(counter, reverse=True):
        by_name[rank.name] = by_name.get(rank.name, 0) + counter[rank]
    return by_name
