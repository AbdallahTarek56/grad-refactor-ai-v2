"""Turn order for a card or board game with skips, reverses and eliminations."""

from __future__ import annotations

CLOCKWISE = 1
COUNTER = -1


def seat_from_dealer(players: list[str], dealer: str) -> list[str]:
    """Rotate the seating so the player after the dealer comes first.

    The dealer ends up last: ["a", "b", "c"] with dealer "a" gives
    ["b", "c", "a"]. Names must match exactly. Raises ValueError if the
    dealer is not seated.
    """
    if dealer not in players:
        raise ValueError(f"{dealer} is not at the table")
    start = (players.index(dealer) + 1) % len(players)
    return players[start:] + players[:start]


class TurnOrder:
    """Tracks whose turn it is around a table of at least two players."""

    def __init__(self, players: list[str], first: str | None = None) -> None:
        if len(players) < 2:
            raise ValueError("need at least two players")
        if len({p.casefold() for p in players}) != len(players):
            raise ValueError("player names must be unique")
        self.players = list(players)
        self.index = self.players.index(first) if first is not None else 0
        self.direction = CLOCKWISE
        self.pending_skips = 0
        self.turns = {p: 0 for p in players}
        self.history: list[str] = []

    @property
    def current(self) -> str:
        return self.players[self.index]

    def _step(self, seats: int) -> int:
        return (self.index + self.direction * seats) % len(self.players)

    def peek_next(self) -> str:
        """Who would play after the current player, counting pending skips."""
        return self.players[self._step(1 + self.pending_skips)]

    def skip(self, count: int = 1) -> None:
        """Make the next `count` players lose their turn at the next advance().

        Skips add up until used. Raises ValueError if count is below 1.
        """
        if count < 1:
            raise ValueError("skip at least one player")
        self.pending_skips += count

    def reverse(self) -> None:
        """Flip the direction of play."""
        self.direction = -self.direction

    def advance(self) -> str:
        """End the current turn and return the new current player.

        The finishing player's turn count goes up by one and the name is
        appended to `history`. Play moves 1 + pending_skips seats in the
        current direction and the pending skips are cleared.
        """
        self.turns[self.current] += 1
        self.history.append(self.current)
        self.index = self._step(1 + self.pending_skips)
        self.pending_skips = 0
        return self.current

    def eliminate(self, name: str) -> None:
        """Remove a player from the table.

        If it is that player's turn, the turn passes to the next player in
        the current direction without counting as a turn. Turn counts of
        the removed player are kept. Raises KeyError for an unknown player
        and ValueError if only one player is left.
        """
        if name not in self.players:
            raise KeyError(name)
        if len(self.players) == 1:
            raise ValueError("cannot eliminate the last player")
        removed = self.players.index(name)
        was_current = removed == self.index
        self.players.pop(removed)
        count = len(self.players)
        if was_current:
            if self.direction == CLOCKWISE:
                self.index = removed % count
            else:
                self.index = (removed - 1) % count
        elif removed < self.index:
            self.index -= 1

    def winner(self) -> str | None:
        """The last player standing, or None while two or more remain."""
        return self.players[0] if len(self.players) == 1 else None


def apply_card(order: TurnOrder, card: str) -> tuple[str | None, int]:
    """Play a card for the current player, then advance the turn.

    The card name is case-insensitive and stripped. "skip" skips the next
    player; "reverse" flips direction, except with exactly two players
    where it acts as a skip; "draw2" makes the next player draw two cards
    and skips them. Any other card has no effect. Returns (player who must
    draw, number of cards), or (None, 0) when nobody draws.
    """
    kind = card.strip().lower()
    penalty: tuple[str | None, int] = (None, 0)
    if kind == "skip":
        order.skip()
    elif kind == "reverse":
        if len(order.players) == 2:
            order.skip()
        else:
            order.reverse()
    elif kind == "draw2":
        penalty = (order.peek_next(), 2)
        order.skip()
    order.advance()
    return penalty


def turn_summary(order: TurnOrder) -> list[tuple[str, int]]:
    """(player, turns taken) for everyone ever seated, most turns first,
    ties in original seating order."""
    seating = list(order.turns)
    return sorted(order.turns.items(), key=lambda item: (-item[1], seating.index(item[0])))
