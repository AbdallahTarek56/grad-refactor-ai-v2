"""Word ladder puzzles: change one letter at a time to turn one word into another."""

from __future__ import annotations

from collections import deque

UNKNOWN = "unknown"
NOT_ONE_LETTER = "not_one_letter"
REPEAT = "repeat"


def normalize(word: str) -> str:
    """Strip and lower-case a word. Raises ValueError unless it is non-empty letters only."""
    cleaned = word.strip().lower()
    if not cleaned or not cleaned.isalpha():
        raise ValueError(f"not a word: {word!r}")
    return cleaned


def hamming(first: str, second: str) -> int:
    """Count positions where two equal-length words differ, ignoring case.

    Raises ValueError when the lengths differ.
    """
    a, b = first.lower(), second.lower()
    if len(a) != len(b):
        raise ValueError("words differ in length")
    return sum(1 for x, y in zip(a, b) if x != y)


def is_step(first: str, second: str) -> bool:
    """True when the words have equal length and differ in exactly one letter.

    Case is ignored; different lengths give False rather than an error.
    """
    if len(first) != len(second):
        return False
    return hamming(first, second) == 1


def check_ladder(steps: list[str], words: set[str]) -> list[tuple[int, str]]:
    """Return the problems of a ladder as (index, reason), [] when it is valid.

    `words` holds lower-case dictionary words. For each position i, in
    order: (i, "unknown") if steps[i] is not in the dictionary, (i,
    "repeat") if the same word appeared earlier, and for i >= 1 (i,
    "not_one_letter") if it is not one step from steps[i - 1]. Words are
    compared case-insensitively. Raises ValueError for fewer than 2 steps.
    """
    if len(steps) < 2:
        raise ValueError("a ladder needs at least two words")
    problems: list[tuple[int, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(steps):
        word = raw.strip().lower()
        if word not in words:
            problems.append((index, UNKNOWN))
        if word in seen:
            problems.append((index, REPEAT))
        seen.add(word)
        if index >= 1 and not is_step(steps[index - 1].strip(), word):
            problems.append((index, NOT_ONE_LETTER))
    return problems


def neighbours(word: str, words: set[str]) -> list[str]:
    """Dictionary words one step from `word`, sorted alphabetically."""
    target = word.lower()
    return sorted(w for w in words if is_step(target, w))


def shortest_ladder(start: str, end: str, words: set[str]) -> list[str] | None:
    """Breadth-first search for a shortest ladder from start to end.

    The start word need not be in the dictionary but every later word must
    be. Neighbours are explored alphabetically, so the result is
    deterministic. Returns [start] when start equals end (ignoring case),
    and None when the lengths differ or no ladder exists.
    """
    first, last = normalize(start), normalize(end)
    if first == last:
        return [first]
    if len(first) != len(last) or last not in words:
        return None
    parents: dict[str, str | None] = {first: None}
    queue = deque([first])
    while queue:
        current = queue.popleft()
        for nxt in neighbours(current, words):
            if nxt in parents:
                continue
            parents[nxt] = current
            if nxt == last:
                path = [nxt]
                while parents[path[-1]] is not None:
                    path.append(parents[path[-1]])
                return path[::-1]
            queue.append(nxt)
    return None


class LadderGame:
    """A player builds a ladder from start toward target one word at a time."""

    def __init__(self, start: str, target: str, words: set[str]) -> None:
        self.words = words
        self.target = normalize(target)
        self.path = [normalize(start)]
        best = shortest_ladder(start, target, words)
        if best is None:
            raise ValueError("this puzzle has no solution")
        self.optimal = len(best) - 1

    @property
    def moves(self) -> int:
        return len(self.path) - 1

    def solved(self) -> bool:
        """True once the last word played is the target."""
        return self.path[-1] == self.target

    def play(self, word: str) -> bool:
        """Append a word and return whether the puzzle is now solved.

        Raises ValueError (path unchanged) when already solved, or the word
        is unknown, already in the path, or not one step from the last word.
        """
        if self.solved():
            raise ValueError("already solved")
        candidate = normalize(word)
        if candidate not in self.words:
            raise ValueError(f"{candidate} is not in the dictionary")
        if candidate in self.path:
            raise ValueError(f"{candidate} was already used")
        if not is_step(self.path[-1], candidate):
            raise ValueError("change exactly one letter")
        self.path.append(candidate)
        return self.solved()

    def undo(self) -> str | None:
        """Remove and return the last played word; None if only the start remains."""
        if len(self.path) == 1:
            return None
        return self.path.pop()

    def score(self) -> int | None:
        """100 minus 10 per move beyond the optimum (never below 0); None until solved."""
        if not self.solved():
            return None
        return max(0, 100 - 10 * (self.moves - self.optimal))
