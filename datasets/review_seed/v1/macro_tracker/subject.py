"""Calorie and macronutrient tracker with a small food catalog."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

KCAL_PER_GRAM = {"protein": 4, "carbs": 4, "fat": 9}
NUTRIENTS = ("kcal", "protein", "carbs", "fat")


@dataclass(frozen=True)
class Food:
    """Nutrition values per 100 g of a food."""

    name: str
    kcal: float
    protein: float
    carbs: float
    fat: float


def food_key(name: str) -> str:
    """Return the lookup key for a food name: lower-case, inner whitespace collapsed to one space, trimmed."""
    return " ".join(name.lower().split())


def scale(food: Food, grams: float) -> dict[str, float]:
    """Return kcal, protein, carbs and fat for `grams` of `food`, each rounded to 1 decimal.

    Values are linear in grams (the food stores values per 100 g). Raises
    ValueError when grams is 0 or negative.
    """
    if grams <= 0:
        raise ValueError("grams must be positive")
    factor = grams / 100
    return {
        "kcal": round(food.kcal * factor, 1),
        "protein": round(food.protein * factor, 1),
        "carbs": round(food.carbs * factor, 1),
        "fat": round(food.fat * factor, 1),
    }


def macro_kcal(protein: float, carbs: float, fat: float) -> float:
    """Return energy from macros in kcal: 4 per gram of protein and carbs, 9 per gram of fat."""
    return (
        protein * KCAL_PER_GRAM["protein"]
        + carbs * KCAL_PER_GRAM["carbs"]
        + fat * KCAL_PER_GRAM["fat"]
    )


def macro_split(protein: float, carbs: float, fat: float) -> dict[str, int]:
    """Return the share of macro energy from each macro as whole percents.

    Each share is round(100 * part / total) with Python's round. When all three
    are 0 every share is 0. Negative grams raise ValueError.
    """
    if min(protein, carbs, fat) < 0:
        raise ValueError("grams cannot be negative")
    total = macro_kcal(protein, carbs, fat)
    if total == 0:
        return {"protein": 0, "carbs": 0, "fat": 0}
    return {
        "protein": round(100 * protein * KCAL_PER_GRAM["protein"] / total),
        "carbs": round(100 * carbs * KCAL_PER_GRAM["carbs"] / total),
        "fat": round(100 * fat * KCAL_PER_GRAM["fat"] / total),
    }


class Tracker:
    """Daily food log measured against a calorie target."""

    def __init__(self, daily_kcal_target: float, catalog: list[Food] | None = None) -> None:
        if daily_kcal_target <= 0:
            raise ValueError("target must be positive")
        self.daily_kcal_target = daily_kcal_target
        self.catalog: dict[str, Food] = {}
        self.entries: dict[date, list[tuple[str, dict[str, float]]]] = {}
        for food in catalog or []:
            self.add_food(food)

    def add_food(self, food: Food) -> str:
        """Add a food to the catalog and return its key; a key already present raises ValueError."""
        key = food_key(food.name)
        if key in self.catalog:
            raise ValueError(f"duplicate food: {food.name!r}")
        self.catalog[key] = food
        return key

    def log(self, day: date, food_name: str, grams: float) -> dict[str, float]:
        """Log `grams` of a catalog food on `day` and return the scaled values.

        The name is matched with food_key. Unknown foods raise KeyError and
        non-positive grams raise ValueError; nothing is logged in either case.
        """
        key = food_key(food_name)
        if key not in self.catalog:
            raise KeyError(food_name)
        values = scale(self.catalog[key], grams)
        self.entries.setdefault(day, []).append((key, values))
        return values

    def totals(self, day: date) -> dict[str, float]:
        """Return summed kcal, protein, carbs and fat for a day, each rounded to 1 decimal (zeros if empty)."""
        sums = dict.fromkeys(NUTRIENTS, 0.0)
        for _, values in self.entries.get(day, []):
            for nutrient in NUTRIENTS:
                sums[nutrient] += values[nutrient]
        return {nutrient: round(amount, 1) for nutrient, amount in sums.items()}

    def remaining(self, day: date) -> float:
        """Return target minus kcal eaten on `day`, rounded to 1 decimal; negative when over."""
        return round(self.daily_kcal_target - self.totals(day)["kcal"], 1)

    def over_target_days(self, start: date, end: date, tolerance_pct: float = 5.0) -> list[date]:
        """Return logged days from `start` to `end` (inclusive) above target plus tolerance.

        A day is over when its kcal is strictly greater than target * (1 +
        tolerance_pct / 100). Days come back in ascending order. Raises ValueError
        when start is after end.
        """
        if start > end:
            raise ValueError("start is after end")
        limit = self.daily_kcal_target * (1 + tolerance_pct / 100)
        over = [d for d in self.entries if start <= d <= end and self.totals(d)["kcal"] > limit]
        return sorted(over)

    def top_foods(self, day: date, n: int = 3) -> list[tuple[str, float]]:
        """Return up to `n` (food key, kcal) pairs for a day, foods logged twice merged.

        Ordered by kcal descending, ties by key ascending. kcal rounded to 1 decimal.
        n of 0 or less gives an empty list.
        """
        if n <= 0:
            return []
        merged: dict[str, float] = {}
        for key, values in self.entries.get(day, []):
            merged[key] = merged.get(key, 0.0) + values["kcal"]
        ranked = sorted(merged.items(), key=lambda item: (-item[1], item[0]))
        return [(key, round(kcal, 1)) for key, kcal in ranked[:n]]
