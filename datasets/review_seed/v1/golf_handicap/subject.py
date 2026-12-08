"""Golf handicap calculations in the style of the World Handicap System.

Score differentials, handicap index from recent rounds, course handicap,
stroke allocation per hole and net scores.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

STANDARD_SLOPE = 113
MAX_INDEX = 54.0
HOLES = 18
WINDOW = 20

# rounds on record -> (how many lowest differentials count, adjustment)
_LOWEST_COUNT = {3: (1, -2.0), 4: (1, -1.0), 5: (1, 0.0), 6: (2, -1.0)}


def round_half_up(value: float, places: int = 0) -> float:
    """Round to `places` decimals with halves going away from zero.

    Unlike round(), 2.5 -> 3.0 and -2.5 -> -3.0.
    """
    factor = 10 ** places
    scaled = abs(value) * factor
    result = math.floor(scaled + 0.5 + 1e-9) / factor
    return result if value >= 0 else -result


def lowest_count(rounds: int) -> tuple[int, float]:
    """Return (differentials used, adjustment) for a number of rounds.

    3 -> (1, -2.0), 4 -> (1, -1.0), 5 -> (1, 0.0), 6 -> (2, -1.0),
    7-8 -> 2, 9-11 -> 3, 12-14 -> 4, 15-16 -> 5, 17-18 -> 6, 19 -> 7 and
    20 or more -> 8, all with no adjustment. Raises ValueError below 3.
    """
    if rounds < 3:
        raise ValueError("at least 3 rounds are needed")
    if rounds in _LOWEST_COUNT:
        return _LOWEST_COUNT[rounds]
    for upper, count in ((8, 2), (11, 3), (14, 4), (16, 5), (18, 6), (19, 7)):
        if rounds <= upper:
            return count, 0.0
    return 8, 0.0


def score_differential(adjusted_gross: int, course_rating: float, slope: int,
                       pcc: int = 0) -> float:
    """(113 / slope) * (adjusted_gross - course_rating - pcc), rounded half up to 1 decimal.

    Raises ValueError unless slope is within 55..155 inclusive.
    """
    if not 55 <= slope <= 155:
        raise ValueError("slope must be 55-155")
    raw = (STANDARD_SLOPE / slope) * (adjusted_gross - course_rating - pcc)
    return round_half_up(raw, 1)


def course_handicap(index: float, slope: int, course_rating: float, par: int) -> int:
    """index * slope / 113 + (course_rating - par), rounded half up to a whole number."""
    return int(round_half_up(index * slope / STANDARD_SLOPE + (course_rating - par)))


def strokes_on_hole(course_hcp: int, stroke_index: int) -> int:
    """Handicap strokes a player receives on a hole.

    Every hole gets course_hcp // 18 strokes, and holes whose stroke index
    is <= course_hcp % 18 get one more. Raises ValueError for a negative
    handicap or a stroke index outside 1..18.
    """
    if course_hcp < 0:
        raise ValueError("plus handicaps are not supported")
    if not 1 <= stroke_index <= HOLES:
        raise ValueError("stroke index must be 1-18")
    base, extra = divmod(course_hcp, HOLES)
    return base + (1 if stroke_index <= extra else 0)


def adjusted_gross(scores: list[int], pars: list[int], stroke_indexes: list[int],
                   course_hcp: int) -> int:
    """Sum hole scores, capping each at net double bogey.

    Net double bogey is par + 2 + strokes received on that hole. The three
    lists must have equal length, else ValueError.
    """
    if not len(scores) == len(pars) == len(stroke_indexes):
        raise ValueError("hole lists differ in length")
    total = 0
    for score, par, index in zip(scores, pars, stroke_indexes):
        cap = par + 2 + strokes_on_hole(course_hcp, index)
        total += min(score, cap)
    return total


@dataclass
class Golfer:
    name: str
    differentials: list[float] = field(default_factory=list)

    def add_round(self, adjusted_gross_score: int, course_rating: float, slope: int,
                  pcc: int = 0) -> float:
        """Store the round's differential (newest last) and return it."""
        diff = score_differential(adjusted_gross_score, course_rating, slope, pcc)
        self.differentials.append(diff)
        return diff

    def handicap_index(self) -> float | None:
        """Handicap index from the newest 20 differentials, or None below 3 rounds.

        Averages the lowest N (see lowest_count), adds the adjustment,
        rounds half up to 1 decimal and caps the result at 54.0.
        """
        recent = self.differentials[-WINDOW:]
        if len(recent) < 3:
            return None
        count, adjustment = lowest_count(len(recent))
        best = sorted(recent)[:count]
        index = round_half_up(sum(best) / count + adjustment, 1)
        return min(index, MAX_INDEX)

    def net_score(self, gross: int, slope: int, course_rating: float, par: int) -> int | None:
        """Gross minus the course handicap from the current index; None without an index."""
        index = self.handicap_index()
        if index is None:
            return None
        return gross - course_handicap(index, slope, course_rating, par)
