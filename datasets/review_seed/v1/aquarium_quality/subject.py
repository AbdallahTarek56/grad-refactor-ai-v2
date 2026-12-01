"""Aquarium water quality: check test kit results against safe ranges per tank type."""

from __future__ import annotations

import math
from datetime import date

RANGES = {
    "freshwater": {
        "temp_c": (24.0, 27.0),
        "ph": (6.5, 7.5),
        "ammonia": (0.0, 0.25),
        "nitrite": (0.0, 0.25),
        "nitrate": (0.0, 40.0),
    },
    "reef": {
        "temp_c": (25.0, 27.0),
        "ph": (8.0, 8.4),
        "ammonia": (0.0, 0.05),
        "nitrite": (0.0, 0.1),
        "nitrate": (0.0, 10.0),
    },
}
ALIASES = {"temp": "temp_c", "temperature": "temp_c", "nh3": "ammonia", "no2": "nitrite", "no3": "nitrate"}
SEVERITY = {"ok": 0, "warn": 1, "critical": 2}


def fahrenheit_to_celsius(fahrenheit: float) -> float:
    """Return (F - 32) * 5 / 9 rounded to 1 decimal."""
    return round((fahrenheit - 32) * 5 / 9, 1)


def normalize_param(name: str) -> str:
    """Return the canonical parameter name: trimmed, lower-cased, aliases such as "NO3" resolved."""
    key = name.strip().lower()
    return ALIASES.get(key, key)


def classify(value: float, low: float, high: float, margin_pct: float = 10.0) -> str:
    """Return "ok", "warn" or "critical" for a value against the range [low, high].

    Inside the range (both ends inclusive) is "ok". Outside but within margin_pct
    percent of the range width from the nearest end (inclusive) is "warn".
    Further away is "critical". Raises ValueError when low > high.
    """
    if low > high:
        raise ValueError("low must not exceed high")
    if low <= value <= high:
        return "ok"
    margin = (high - low) * margin_pct / 100
    distance = low - value if value < low else value - high
    return "warn" if distance <= margin + 1e-9 else "critical"


class Tank:
    """One aquarium with its dated test results."""

    def __init__(self, name: str, kind: str, volume_liters: float) -> None:
        kind = kind.strip().lower()
        if kind not in RANGES:
            raise ValueError(f"unknown tank kind: {kind!r}")
        if volume_liters <= 0:
            raise ValueError("volume must be positive")
        self.name = name
        self.kind = kind
        self.volume_liters = volume_liters
        self.tests: dict[date, dict[str, float]] = {}

    def record(self, taken_on: date, readings: dict[str, float]) -> dict[str, str]:
        """Store a test and return each parameter's status.

        Parameter names are normalized; "temp_f" is converted to temp_c. A name
        with no range for this tank kind raises ValueError and nothing is stored.
        Recording the same date again merges the new values over the old ones.
        """
        ranges = RANGES[self.kind]
        cleaned: dict[str, float] = {}
        for raw_name, value in readings.items():
            name = normalize_param(raw_name)
            if name == "temp_f":
                name, value = "temp_c", fahrenheit_to_celsius(value)
            if name not in ranges:
                raise ValueError(f"no range for {raw_name!r} in a {self.kind} tank")
            cleaned[name] = value
        self.tests.setdefault(taken_on, {}).update(cleaned)
        return {name: classify(value, *ranges[name]) for name, value in cleaned.items()}

    def worst_status(self, taken_on: date) -> str:
        """Return the most severe status in the test from that date; KeyError if there was none."""
        ranges = RANGES[self.kind]
        worst = "ok"
        for name, value in self.tests[taken_on].items():
            status = classify(value, *ranges[name])
            if SEVERITY[status] > SEVERITY[worst]:
                worst = status
        return worst

    def history(self, param: str) -> list[tuple[date, float]]:
        """Return (date, value) for a parameter across tests, oldest first; tests without it are skipped."""
        name = normalize_param(param)
        return [(d, values[name]) for d, values in sorted(self.tests.items()) if name in values]

    def trend(self, param: str, last_n: int = 3) -> str:
        """Return "rising", "falling" or "steady" over the last `last_n` values of a parameter.

        The newest value is compared with the oldest of those values. A change of
        more than 5 percent of the range width is a trend; anything up to and
        including that is "steady". Fewer than 2 values give "steady".
        """
        values = [v for _, v in self.history(param)][-last_n:]
        if len(values) < 2:
            return "steady"
        low, high = RANGES[self.kind][normalize_param(param)]
        threshold = (high - low) * 0.05
        change = values[-1] - values[0]
        if change > threshold:
            return "rising"
        if change < -threshold:
            return "falling"
        return "steady"

    def water_change_liters(self, param: str, target: float) -> int:
        """Return whole liters (rounded up) to replace so the latest value drops to `target`.

        Fresh water is assumed to contain none of the parameter, so the fraction to
        change is 1 - target / current. Returns 0 when the current value is already
        at or below target. Raises ValueError when there is no reading or target < 0.
        """
        if target < 0:
            raise ValueError("target cannot be negative")
        history = self.history(param)
        if not history:
            raise ValueError(f"no readings for {param!r}")
        current = history[-1][1]
        if current <= target:
            return 0
        return math.ceil(round(self.volume_liters * (1 - target / current), 6))
