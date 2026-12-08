"""Grading harvested produce into market classes."""

from __future__ import annotations

import random
from collections.abc import Sequence

#: Market classes from best to worst.
GRADES = ("extra", "I", "II")

#: Highest share of defective units each class tolerates.
MAX_DEFECTS = {"extra": 0.02, "I": 0.05, "II": 0.10}

#: Smallest mean unit weight in grams for each class, per crop.
MIN_UNIT_G = {
    "tomato": {"extra": 120.0, "I": 90.0, "II": 60.0},
    "apple": {"extra": 180.0, "I": 150.0, "II": 110.0},
    "pepper": {"extra": 150.0, "I": 120.0, "II": 80.0},
}


def grade_rank(grade: str) -> int:
    """Position of a class, 0 for the best."""
    return GRADES.index(grade)


def meets(grade: str, minimum: str) -> bool:
    """True when ``grade`` is the ``minimum`` class or a better one."""
    if grade not in GRADES:
        return False
    return grade_rank(grade) <= grade_rank(minimum)


def grade_sample(crop: str, unit_weights_g: Sequence[float], defective: int) -> str:
    """The best class a sample reaches, or ``"reject"``.

    A class is reached when the share of defective units is at most the class
    limit and the mean unit weight is at least the class minimum for the crop.
    """
    if not unit_weights_g:
        raise ValueError("the sample is empty")
    if not 0 <= defective <= len(unit_weights_g):
        raise ValueError("defective count does not fit the sample")
    defect_rate = defective / len(unit_weights_g)
    mean_g = sum(unit_weights_g) / len(unit_weights_g)
    sizes = MIN_UNIT_G[crop]
    for grade in GRADES:
        if defect_rate <= MAX_DEFECTS[grade] and mean_g >= sizes[grade]:
            return grade
    return "reject"


def inspection_sample(crate_ids: Sequence[str], size: int, seed: int) -> list[str]:
    """Crates to open for a quality inspection, in id order.

    The draw is repeatable from the seed written on the inspection sheet, so
    a second inspector can open exactly the same crates.
    """
    rng = random.Random(seed)
    chosen = rng.sample(list(crate_ids), min(size, len(crate_ids)))
    return sorted(chosen)
