"""Spelling-bee word game: seven letters, one of them required in every word."""

from __future__ import annotations

import math

MIN_LENGTH = 4
PANGRAM_BONUS = 7
RANKS = [
    ("Beginner", 0),
    ("Good Start", 2),
    ("Moving Up", 5),
    ("Good", 8),
    ("Solid", 15),
    ("Nice", 25),
    ("Great", 40),
    ("Amazing", 50),
    ("Genius", 70),
]


class Rejected(ValueError):
    """A guess that does not count; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Puzzle:
    """A centre letter plus six outer letters, all distinct, stored lower-case."""

    def __init__(self, centre: str, outer: str) -> None:
        self.centre = centre.strip().lower()
        self.outer = outer.strip().lower()
        if len(self.centre) != 1 or not self.centre.isalpha():
            raise ValueError("centre must be a single letter")
        if len(self.outer) != 6 or not self.outer.isalpha():
            raise ValueError("there must be six outer letters")
        if len(set(self.outer + self.centre)) != 7:
            raise ValueError("letters must be distinct")
        self.letters = set(self.outer + self.centre)

    def problem(self, word: str) -> str | None:
        """First rule the word breaks, or None if it is playable.

        Checked in this order: "too_short" (fewer than 4 letters),
        "bad_letter" (a letter outside the puzzle), "missing_centre". The
        word is compared lower-cased; letters may repeat.
        """
        lowered = word.lower()
        if len(lowered) < MIN_LENGTH:
            return "too_short"
        if any(ch not in self.letters for ch in lowered):
            return "bad_letter"
        if self.centre not in lowered:
            return "missing_centre"
        return None

    def is_pangram(self, word: str) -> bool:
        """True when the word uses all seven letters at least once."""
        return set(word.lower()) >= self.letters

    def word_score(self, word: str) -> int:
        """1 point for a 4-letter word, otherwise 1 point per letter, plus 7
        for a pangram. Does not check that the word is playable."""
        points = 1 if len(word) == MIN_LENGTH else len(word)
        if self.is_pangram(word):
            points += PANGRAM_BONUS
        return points


def max_score(puzzle: Puzzle, dictionary: set[str]) -> int:
    """Total score of every playable dictionary word (0 when none are)."""
    return sum(puzzle.word_score(w) for w in dictionary if puzzle.problem(w) is None)


def rank_for(score: int, maximum: int) -> str:
    """Name of the highest rank reached.

    A rank's threshold is ceil(maximum * percent / 100); reaching the
    threshold exactly earns the rank. Raises ValueError if maximum <= 0.
    """
    if maximum <= 0:
        raise ValueError("maximum must be positive")
    reached = RANKS[0][0]
    for name, percent in RANKS:
        if score >= math.ceil(maximum * percent / 100):
            reached = name
    return reached


def hint_grid(words: list[str]) -> dict[str, int]:
    """Count words by their first two letters (lower-cased), keys sorted.

    Words shorter than two letters are skipped; [] gives {}.
    """
    counts: dict[str, int] = {}
    for word in words:
        if len(word) < 2:
            continue
        prefix = word[:2].lower()
        counts[prefix] = counts.get(prefix, 0) + 1
    return dict(sorted(counts.items()))


class BeeGame:
    """A puzzle being played against a word list."""

    def __init__(self, puzzle: Puzzle, dictionary: set[str]) -> None:
        self.puzzle = puzzle
        self.answers = {w.lower() for w in dictionary if puzzle.problem(w) is None}
        self.maximum = max_score(puzzle, self.answers)
        self.found: list[str] = []
        self.score = 0

    def guess(self, word: str) -> int:
        """Try a word and return the points it earns.

        The guess is stripped and lower-cased. Raises Rejected with reason
        from Puzzle.problem first, then "not_in_list" for a word missing
        from the dictionary and "already_found" for a repeat.
        """
        cleaned = word.strip().lower()
        reason = self.puzzle.problem(cleaned)
        if reason is not None:
            raise Rejected(reason)
        if cleaned not in self.answers:
            raise Rejected("not_in_list")
        if cleaned in self.found:
            raise Rejected("already_found")
        points = self.puzzle.word_score(cleaned)
        self.found.append(cleaned)
        self.score += points
        return points

    def rank(self) -> str:
        """rank_for the current score against this game's maximum."""
        return rank_for(self.score, self.maximum)

    def remaining_hints(self) -> dict[str, int]:
        """hint_grid of the answers not found yet."""
        return hint_grid(sorted(self.answers - set(self.found)))
