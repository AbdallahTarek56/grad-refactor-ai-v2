"""Single-elimination tournament bracket with seeding and byes."""

from __future__ import annotations

from dataclasses import dataclass


def next_power_of_two(count: int) -> int:
    """Return the smallest power of two that is >= count (1 -> 1, 5 -> 8).

    Raises ValueError when count is below 1.
    """
    if count < 1:
        raise ValueError("count must be at least 1")
    size = 1
    while size < count:
        size *= 2
    return size


def seed_order(size: int) -> list[int]:
    """Return the 1-based seeds in bracket position order.

    Seeds are placed so that the top two can only meet in the final:
    size 4 gives [1, 4, 2, 3] and size 8 gives [1, 8, 4, 5, 2, 7, 3, 6].
    Adjacent positions play each other in round one. Raises ValueError if
    size is not a power of two of at least 2.
    """
    if size < 2 or next_power_of_two(size) != size:
        raise ValueError("bracket size must be a power of two >= 2")
    order = [1]
    while len(order) < size:
        mirror = len(order) * 2 + 1
        expanded: list[int] = []
        for seed in order:
            expanded.extend([seed, mirror - seed])
        order = expanded
    return order


def round_name(matches_in_round: int) -> str:
    """Name a round by how many matches it has.

    1 -> "Final", 2 -> "Semifinals", 4 -> "Quarterfinals", otherwise
    "Round of N" where N is twice the match count. Raises ValueError for
    fewer than one match.
    """
    if matches_in_round < 1:
        raise ValueError("a round has at least one match")
    names = {1: "Final", 2: "Semifinals", 4: "Quarterfinals"}
    return names.get(matches_in_round, f"Round of {matches_in_round * 2}")


@dataclass
class Match:
    home: str | None = None
    away: str | None = None
    winner: str | None = None

    def loser(self) -> str | None:
        """Return the player who lost a decided match, None otherwise.

        A bye (one empty side) has no loser.
        """
        if self.winner is None:
            return None
        return self.away if self.winner == self.home else self.home


class Bracket:
    """A knockout bracket. Entrants are given in seed order (index 0 = seed 1)."""

    def __init__(self, entrants: list[str]) -> None:
        if len(entrants) < 2:
            raise ValueError("a bracket needs at least two entrants")
        seen: set[str] = set()
        for name in entrants:
            key = name.strip().casefold()
            if key in seen:
                raise ValueError(f"duplicate entrant {name!r}")
            seen.add(key)
        size = next_power_of_two(len(entrants))
        slots: list[str | None] = list(entrants) + [None] * (size - len(entrants))
        order = seed_order(size)
        first = [
            Match(slots[order[i] - 1], slots[order[i + 1] - 1]) for i in range(0, size, 2)
        ]
        self.rounds: list[list[Match]] = [first]
        count = len(first) // 2
        while count >= 1:
            self.rounds.append([Match() for _ in range(count)])
            count //= 2
        for match in first:
            if match.away is None:
                match.winner = match.home
        self._advance()

    def _advance(self) -> None:
        for index in range(len(self.rounds) - 1):
            for position, match in enumerate(self.rounds[index]):
                if match.winner is None:
                    continue
                target = self.rounds[index + 1][position // 2]
                if position % 2 == 0:
                    target.home = match.winner
                else:
                    target.away = match.winner

    def record_result(self, round_number: int, match_number: int, winner: str) -> None:
        """Record the winner of a match; both numbers are 1-based.

        The winner moves into the next round (even match positions fill the
        home side, odd ones the away side). Raises IndexError for an unknown
        round or match, and ValueError when the match is not ready (a side
        is still empty), already decided, or `winner` is not one of its two
        players (exact, case-sensitive match).
        """
        if not 1 <= round_number <= len(self.rounds):
            raise IndexError("no such round")
        matches = self.rounds[round_number - 1]
        if not 1 <= match_number <= len(matches):
            raise IndexError("no such match")
        match = matches[match_number - 1]
        if match.home is None or match.away is None:
            raise ValueError("match is not ready")
        if match.winner is not None:
            raise ValueError("match already decided")
        if winner not in (match.home, match.away):
            raise ValueError(f"{winner!r} is not playing in this match")
        match.winner = winner
        self._advance()

    def champion(self) -> str | None:
        """Return the winner of the final, or None while it is undecided."""
        return self.rounds[-1][0].winner

    def pending_matches(self) -> list[tuple[int, int, str, str]]:
        """List playable matches as (round, match, home, away), 1-based.

        Only matches with both players known and no winner are included,
        ordered by round and then by match number.
        """
        pending = []
        for r_index, matches in enumerate(self.rounds, start=1):
            for m_index, match in enumerate(matches, start=1):
                if match.winner is None and match.home and match.away:
                    pending.append((r_index, m_index, match.home, match.away))
        return pending

    def eliminated(self) -> list[str]:
        """Return the losers of decided matches, by round then match order.

        Byes are not counted as eliminations.
        """
        losers = []
        for matches in self.rounds:
            for match in matches:
                loser = match.loser()
                if loser is not None:
                    losers.append(loser)
        return losers

    def round_names(self) -> list[str]:
        """Return the name of every round from first to final."""
        return [round_name(len(matches)) for matches in self.rounds]
