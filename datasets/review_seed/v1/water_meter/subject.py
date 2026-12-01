"""Household water meter: usage between readings, rollover, night leak checks, bills."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time

METER_MAX_L = 1_000_000  # the dial shows 0 .. 999_999 liters, then rolls over to 0
DEFAULT_TIERS: list[tuple[float | None, float]] = [(10.0, 1.5), (20.0, 2.75), (None, 4.0)]


@dataclass(frozen=True)
class Reading:
    taken_at: datetime
    liters: int


def parse_reading(line: str) -> Reading:
    """Parse "YYYY-MM-DDTHH:MM <liters>" (any whitespace between) into a Reading.

    Raises ValueError for a bad timestamp, a non-integer value, or a value outside
    0 .. METER_MAX_L - 1.
    """
    parts = line.split()
    if len(parts) != 2:
        raise ValueError(f"bad line: {line!r}")
    taken_at = datetime.fromisoformat(parts[0])
    liters = int(parts[1])
    if not 0 <= liters < METER_MAX_L:
        raise ValueError(f"meter value out of range: {liters}")
    return Reading(taken_at, liters)


def delta_liters(previous: int, current: int, meter_max: int = METER_MAX_L) -> int:
    """Return liters used between two dial values.

    If current is lower than previous the dial rolled over once, so the result is
    meter_max - previous + current. Values outside 0 .. meter_max - 1 raise ValueError.
    """
    for value in (previous, current):
        if not 0 <= value < meter_max:
            raise ValueError(f"dial value out of range: {value}")
    if current >= previous:
        return current - previous
    return meter_max - previous + current


def intervals(readings: list[Reading]) -> list[tuple[datetime, datetime, int]]:
    """Return (start, end, liters) for each pair of neighbouring readings in time order.

    Input order does not matter. Two readings with the same timestamp raise
    ValueError. Fewer than two readings give an empty list.
    """
    ordered = sorted(readings, key=lambda r: r.taken_at)
    result = []
    for earlier, later in zip(ordered, ordered[1:]):
        if earlier.taken_at == later.taken_at:
            raise ValueError(f"duplicate reading at {later.taken_at}")
        result.append((earlier.taken_at, later.taken_at, delta_liters(earlier.liters, later.liters)))
    return result


def flow_rate_lph(start: datetime, end: datetime, liters: int) -> float:
    """Return liters per hour over [start, end], rounded to 2 decimals; ValueError unless end is after start."""
    hours = (end - start).total_seconds() / 3600
    if hours <= 0:
        raise ValueError("end must be after start")
    return round(liters / hours, 2)


def daily_usage(readings: list[Reading]) -> dict[date, int]:
    """Return liters per calendar day; each interval counts fully on the date its start falls on."""
    usage: dict[date, int] = {}
    for start, _, liters in intervals(readings):
        usage[start.date()] = usage.get(start.date(), 0) + liters
    return usage


def night_leak_days(
    readings: list[Reading],
    night_start: time = time(2, 0),
    night_end: time = time(5, 0),
    min_lph: float = 1.0,
) -> list[date]:
    """Return dates (ascending) on which water ran all night, a sign of a leak.

    Only intervals that start at or after night_start and end at or before
    night_end on the same date are looked at. A date is reported when it has at
    least one such interval and every one of them has a flow of at least min_lph.
    """
    nights: dict[date, list[float]] = {}
    for start, end, liters in intervals(readings):
        if start.date() != end.date():
            continue
        if start.time() >= night_start and end.time() <= night_end:
            nights.setdefault(start.date(), []).append(flow_rate_lph(start, end, liters))
    return sorted(day for day, rates in nights.items() if all(r >= min_lph for r in rates))


def tiered_bill(liters: int, tiers: list[tuple[float | None, float]] | None = None) -> float:
    """Return the price for `liters`, charged per cubic meter in tiers, rounded to 2 decimals.

    Each tier is (size in m3, price per m3); a size of None means unlimited and
    must be last. The default is 10 m3 at 1.5, the next 20 m3 at 2.75, the rest at
    4.0. Negative liters raise ValueError.
    """
    if liters < 0:
        raise ValueError("liters cannot be negative")
    remaining = liters / 1000
    cost = 0.0
    for size, price in tiers if tiers is not None else DEFAULT_TIERS:
        portion = remaining if size is None else min(remaining, size)
        cost += portion * price
        remaining -= portion
        if remaining <= 0:
            break
    return round(cost, 2)


class MeterLog:
    """Readings added in time order with a running total."""

    def __init__(self) -> None:
        self.readings: list[Reading] = []
        self.total_liters = 0

    def add(self, reading: Reading) -> int:
        """Append a reading and return liters used since the previous one (0 for the first).

        A reading not strictly later than the last one raises ValueError and is
        not stored.
        """
        if not self.readings:
            self.readings.append(reading)
            return 0
        last = self.readings[-1]
        if reading.taken_at <= last.taken_at:
            raise ValueError("readings must be added in time order")
        used = delta_liters(last.liters, reading.liters)
        self.readings.append(reading)
        self.total_liters += used
        return used

    def busiest_interval(self) -> tuple[datetime, datetime, int] | None:
        """Return the interval with the most liters (earliest wins a tie), or None with fewer than 2 readings."""
        best = None
        for item in intervals(self.readings):
            if best is None or item[2] > best[2]:
                best = item
        return best
