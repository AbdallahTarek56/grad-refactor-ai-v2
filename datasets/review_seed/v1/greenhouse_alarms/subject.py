"""Greenhouse sensor alarms with hysteresis so values near a limit do not flap."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime


def normalize_sensor(name: str) -> str:
    """Return a sensor id: trimmed, lower-case, runs of spaces or dashes turned into one underscore.

    Raises ValueError when nothing is left.
    """
    words = name.replace("-", " ").lower().split()
    if not words:
        raise ValueError("empty sensor name")
    return "_".join(words)


def dew_point(temp_c: float, humidity_pct: float) -> float:
    """Return the dew point in C (Magnus formula, a=17.62, b=243.12), rounded to 1 decimal.

    Humidity must be above 0 and at most 100, otherwise ValueError.
    """
    if not 0 < humidity_pct <= 100:
        raise ValueError("humidity must be in (0, 100]")
    a, b = 17.62, 243.12
    gamma = math.log(humidity_pct / 100) + a * temp_c / (b + temp_c)
    return round(b * gamma / (a - gamma), 1)


@dataclass(frozen=True)
class AlarmRule:
    sensor: str
    low: float | None = None
    high: float | None = None
    hysteresis: float = 0.0


class GreenhouseMonitor:
    """Tracks one high/low alarm per sensor.

    A high alarm is raised when a value is >= high and cleared once a value is
    strictly below high - hysteresis. A low alarm is raised when a value is <= low
    and cleared once a value is strictly above low + hysteresis.
    """

    def __init__(self, rules: list[AlarmRule] | None = None) -> None:
        self.rules: dict[str, AlarmRule] = {}
        self.state: dict[str, tuple[str, datetime]] = {}
        self.events: list[tuple[datetime, str, str, str]] = []
        for rule in rules or []:
            self.add_rule(rule)

    def add_rule(self, rule: AlarmRule) -> str:
        """Register a rule under its normalized sensor id and return the id.

        Raises ValueError when hysteresis is negative, when neither limit is set,
        when low is not strictly below high, or when the sensor already has a rule.
        """
        key = normalize_sensor(rule.sensor)
        if rule.hysteresis < 0:
            raise ValueError("hysteresis cannot be negative")
        if rule.low is None and rule.high is None:
            raise ValueError("rule needs a low or a high limit")
        if rule.low is not None and rule.high is not None and rule.low >= rule.high:
            raise ValueError("low must be below high")
        if key in self.rules:
            raise ValueError(f"duplicate rule for {key}")
        self.rules[key] = rule
        return key

    def _log(self, at: datetime, sensor: str, kind: str, action: str) -> str:
        self.events.append((at, sensor, kind, action))
        return f"{action} {kind} {sensor}"

    def feed(self, sensor: str, value: float, at: datetime) -> list[str]:
        """Process one reading and return the messages it caused, in order.

        Messages look like "RAISE high air_temp" or "CLEAR low soil_moisture". A
        clear is reported before a raise caused by the same reading. Unknown
        sensors raise KeyError.
        """
        key = normalize_sensor(sensor)
        rule = self.rules[key]
        messages = []
        current = self.state.get(key)
        if current is not None:
            kind = current[0]
            if kind == "high" and value < rule.high - rule.hysteresis:
                del self.state[key]
                messages.append(self._log(at, key, "high", "CLEAR"))
            elif kind == "low" and value > rule.low + rule.hysteresis:
                del self.state[key]
                messages.append(self._log(at, key, "low", "CLEAR"))
        if key not in self.state:
            if rule.high is not None and value >= rule.high:
                self.state[key] = ("high", at)
                messages.append(self._log(at, key, "high", "RAISE"))
            elif rule.low is not None and value <= rule.low:
                self.state[key] = ("low", at)
                messages.append(self._log(at, key, "low", "RAISE"))
        return messages

    def active(self) -> list[tuple[str, str]]:
        """Return (sensor, kind) for every active alarm, sorted by sensor id."""
        return sorted((sensor, kind) for sensor, (kind, _) in self.state.items())

    def raise_count(self, sensor: str) -> int:
        """Return how many alarms (high or low) were raised for a sensor so far."""
        key = normalize_sensor(sensor)
        return sum(1 for _, s, _, action in self.events if s == key and action == "RAISE")

    def alarm_minutes(self, sensor: str, until: datetime) -> float:
        """Return total minutes the sensor spent in alarm, rounded to 1 decimal.

        Each raise is paired with the next clear of the same sensor; an alarm still
        active is counted up to `until`.
        """
        key = normalize_sensor(sensor)
        total = 0.0
        started: datetime | None = None
        for at, s, _, action in self.events:
            if s != key:
                continue
            if action == "RAISE":
                started = at
            elif started is not None:
                total += (at - started).total_seconds() / 60
                started = None
        if started is not None:
            total += (until - started).total_seconds() / 60
        return round(total, 1)
