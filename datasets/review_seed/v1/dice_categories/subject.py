"""Yahtzee-style scoring of five dice into categories, plus a score sheet."""

from __future__ import annotations

from collections import Counter

UPPER = ["ones", "twos", "threes", "fours", "fives", "sixes"]
LOWER = [
    "three_of_a_kind",
    "four_of_a_kind",
    "full_house",
    "small_straight",
    "large_straight",
    "yahtzee",
    "chance",
]
CATEGORIES = UPPER + LOWER
FIXED = {"full_house": 25, "small_straight": 30, "large_straight": 40, "yahtzee": 50}
UPPER_BONUS_AT = 63
UPPER_BONUS = 35
EXTRA_YAHTZEE = 100


def normalize_category(name: str) -> str:
    """Turn "Full House" or " full-house " into "full_house".

    Case is ignored, surrounding whitespace removed and inner spaces or
    hyphens become underscores. Raises KeyError for an unknown category.
    """
    key = name.strip().lower().replace("-", "_").replace(" ", "_")
    if key not in CATEGORIES:
        raise KeyError(name)
    return key


def check_dice(dice: list[int]) -> None:
    """Raise ValueError unless there are exactly five dice, each 1 to 6."""
    if len(dice) != 5:
        raise ValueError("exactly five dice are needed")
    for die in dice:
        if not 1 <= die <= 6:
            raise ValueError(f"die value {die} is not 1-6")


def _has_run(values: set[int], length: int) -> bool:
    for start in range(1, 8 - length):
        if all(v in values for v in range(start, start + length)):
            return True
    return False


def score(dice: list[int], category: str) -> int:
    """Return the points the dice earn in a category.

    Upper categories sum the dice showing that face. Three/four of a kind
    sum all dice when at least 3/4 dice match (a yahtzee counts). Full
    house is exactly a triple plus a pair (a yahtzee does not count) for
    25. A small straight (any 4-run) is 30, a large straight (5-run) 40,
    a yahtzee (all five equal) 50 and chance sums all dice. A category the
    dice do not satisfy scores 0. Raises ValueError for bad dice and
    KeyError for an unknown category.
    """
    check_dice(dice)
    key = normalize_category(category)
    counts = Counter(dice)
    most = max(counts.values())
    if key in UPPER:
        face = UPPER.index(key) + 1
        return face * counts[face]
    if key == "three_of_a_kind":
        return sum(dice) if most >= 3 else 0
    if key == "four_of_a_kind":
        return sum(dice) if most >= 4 else 0
    if key == "full_house":
        return FIXED[key] if sorted(counts.values()) == [2, 3] else 0
    if key == "small_straight":
        return FIXED[key] if _has_run(set(dice), 4) else 0
    if key == "large_straight":
        return FIXED[key] if _has_run(set(dice), 5) else 0
    if key == "yahtzee":
        return FIXED[key] if most == 5 else 0
    return sum(dice)


def best_category(dice: list[int], used: set[str] | None = None) -> str:
    """Return the open category with the highest score for these dice.

    `used` holds normalized names that are no longer available. Ties go to
    the category listed first in CATEGORIES. Raises ValueError when every
    category is used.
    """
    taken = used or set()
    open_categories = [c for c in CATEGORIES if c not in taken]
    if not open_categories:
        raise ValueError("no categories left")
    best = open_categories[0]
    best_points = score(dice, best)
    for category in open_categories[1:]:
        points = score(dice, category)
        if points > best_points:
            best, best_points = category, points
    return best


class ScoreSheet:
    """One player's sheet. Each category can be filled once."""

    def __init__(self) -> None:
        self.boxes: dict[str, int] = {}
        self.yahtzee_bonus = 0

    def record(self, category: str, dice: list[int]) -> int:
        """Fill a category with the dice and return the points written in it.

        Rolling another yahtzee after the yahtzee box already holds 50 adds
        100 to `yahtzee_bonus` (not to the returned value), whatever box is
        filled. Raises ValueError if the category is already filled, plus
        the errors of score().
        """
        key = normalize_category(category)
        if key in self.boxes:
            raise ValueError(f"{key} is already filled")
        points = score(dice, key)
        is_yahtzee = len(set(dice)) == 1
        if is_yahtzee and self.boxes.get("yahtzee") == FIXED["yahtzee"]:
            self.yahtzee_bonus += EXTRA_YAHTZEE
        self.boxes[key] = points
        return points

    def upper_total(self) -> int:
        """Sum of the filled upper boxes, without the bonus."""
        return sum(points for key, points in self.boxes.items() if key in UPPER)

    def upper_bonus(self) -> int:
        """35 when the upper total is 63 or more, else 0."""
        return UPPER_BONUS if self.upper_total() >= UPPER_BONUS_AT else 0

    def total(self) -> int:
        """All filled boxes plus the upper bonus and the yahtzee bonus."""
        return sum(self.boxes.values()) + self.upper_bonus() + self.yahtzee_bonus

    def remaining(self) -> list[str]:
        """Unfilled categories in CATEGORIES order."""
        return [c for c in CATEGORIES if c not in self.boxes]
