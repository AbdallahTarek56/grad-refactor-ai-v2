"""Deterministic card deck handling: build, shuffle by index list, cut and deal.

Randomness stays outside this module: a shuffle is described by a list of
indices that the caller produced (for example from a seeded generator).
"""

from __future__ import annotations

from dataclasses import dataclass

RANKS = "23456789TJQKA"
SUITS = "CDHS"


@dataclass(frozen=True)
class Card:
    rank: str
    suit: str

    def __str__(self) -> str:
        return self.rank + self.suit


def parse_card(text: str) -> Card:
    """Parse a card code such as "As", "td" or "10h" (case-insensitive).

    "10" is accepted as a synonym for "T". Surrounding whitespace is
    ignored. Raises ValueError for an unknown rank or suit.
    """
    code = text.strip().upper()
    if code.startswith("10"):
        code = "T" + code[2:]
    if len(code) != 2 or code[0] not in RANKS or code[1] not in SUITS:
        raise ValueError(f"not a card: {text!r}")
    return Card(code[0], code[1])


def build_deck(decks: int = 1) -> list[Card]:
    """Return `decks` standard 52-card decks in new-deck order.

    Within one deck cards are ordered by suit (clubs, diamonds, hearts,
    spades) and within a suit from 2 up to ace; additional decks follow
    one after another. Raises ValueError if decks is below 1.
    """
    if decks < 1:
        raise ValueError("need at least one deck")
    single = [Card(rank, suit) for suit in SUITS for rank in RANKS]
    return single * decks


def shuffle_by_indices(deck: list[Card], indices: list[int]) -> list[Card]:
    """Return a new list where position i holds deck[indices[i]].

    `indices` must be a permutation of range(len(deck)); otherwise
    ValueError is raised. The input deck is not modified.
    """
    if sorted(indices) != list(range(len(deck))):
        raise ValueError("indices must be a permutation of the deck positions")
    return [deck[i] for i in indices]


def cut(deck: list[Card], position: int) -> list[Card]:
    """Move the top `position` cards (index 0 is the top) under the rest.

    Requires 0 < position < len(deck), else ValueError. Returns a new list.
    """
    if not 0 < position < len(deck):
        raise ValueError("cut must leave cards in both packets")
    return deck[position:] + deck[:position]


def deal(deck: list[Card], players: int, cards_each: int) -> tuple[list[list[Card]], list[Card]]:
    """Deal one card at a time round the table, top card first.

    Player 0 gets the first card, player 1 the second and so on, until
    every player holds cards_each cards. Returns (hands, stock) where
    stock is the undealt remainder in order. Raises ValueError if players
    or cards_each is below 1 or the deck is too small.
    """
    if players < 1 or cards_each < 1:
        raise ValueError("players and cards_each must be at least 1")
    needed = players * cards_each
    if needed > len(deck):
        raise ValueError(f"need {needed} cards, deck has {len(deck)}")
    hands: list[list[Card]] = [[] for _ in range(players)]
    for index in range(needed):
        hands[index % players].append(deck[index])
    return hands, deck[needed:]


def sort_hand(hand: list[Card], trump: str | None = None) -> list[Card]:
    """Return the hand grouped by suit and ordered high card first.

    Suits follow the order C, D, H, S except that the trump suit (if given,
    case-insensitive) comes first. Within a suit the ace is first and the 2
    last. The input list is not modified.
    """
    trump_suit = trump.upper() if trump else None

    def key(card: Card) -> tuple[int, int, int]:
        is_trump = 0 if card.suit == trump_suit else 1
        return is_trump, SUITS.index(card.suit), -RANKS.index(card.rank)

    return sorted(hand, key=key)


class Shoe:
    """A dealing shoe of several decks, shuffled once by a caller-given order."""

    def __init__(self, decks: int, indices: list[int]) -> None:
        self.cards = shuffle_by_indices(build_deck(decks), indices)
        self.total = len(self.cards)
        self.dealt: list[Card] = []

    def draw(self, count: int = 1) -> list[Card]:
        """Take `count` cards from the top; they are appended to `dealt`.

        Raises ValueError if count is below 1 or more than the cards left.
        """
        if count < 1:
            raise ValueError("draw at least one card")
        if count > len(self.cards):
            raise ValueError("not enough cards in the shoe")
        drawn, self.cards = self.cards[:count], self.cards[count:]
        self.dealt.extend(drawn)
        return drawn

    def needs_shuffle(self, threshold: float = 0.25) -> bool:
        """True when the fraction of cards left is strictly below threshold."""
        return len(self.cards) / self.total < threshold
