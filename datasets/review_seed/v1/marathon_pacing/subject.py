"""Marathon pacing: time parsing, split tables and an in-race pace tracker.

Times are seconds, distances kilometres unless a name says otherwise.
"""

from __future__ import annotations

import math

MARATHON_KM = 42.195
KM_PER_MILE = 1.609344


def _half_up(value: float, places: int = 0) -> float:
    factor = 10 ** places
    return math.floor(value * factor + 0.5) / factor


def parse_time(text: str) -> int:
    """Parse "H:MM:SS" or "M:SS" into whole seconds.

    Surrounding whitespace is ignored. The leading field may be any
    non-negative integer; the minute field of the 3-part form and the
    seconds field must be 0-59. Raises ValueError for any other shape.
    """
    parts = text.strip().split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError(f"bad time {text!r}")
    numbers = [int(p) for p in parts]
    for value in numbers[1:]:
        if value > 59:
            raise ValueError(f"bad time {text!r}")
    if len(numbers) == 2:
        minutes, seconds = numbers
        return minutes * 60 + seconds
    hours, minutes, seconds = numbers
    return hours * 3600 + minutes * 60 + seconds


def format_time(seconds: float) -> str:
    """Format seconds as "H:MM:SS" from one hour up, otherwise "M:SS".

    Fractions are rounded half up to whole seconds first, so 3599.5 shows
    as "1:00:00". Raises ValueError for negative input.
    """
    if seconds < 0:
        raise ValueError("time cannot be negative")
    total = int(_half_up(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def pace_per_km(total_seconds: float, distance_km: float) -> float:
    """Average seconds per kilometre, rounded half up to 0.1 s.

    Raises ValueError when distance_km is not positive.
    """
    if distance_km <= 0:
        raise ValueError("distance must be positive")
    return _half_up(total_seconds / distance_km, 1)


def pace_per_mile(seconds_per_km: float) -> float:
    """Convert a per-kilometre pace to seconds per mile, rounded half up to 0.1 s."""
    return _half_up(seconds_per_km * KM_PER_MILE, 1)


def split_table(target_seconds: int, distance_km: float = MARATHON_KM,
                every_km: float = 5.0) -> list[tuple[float, int]]:
    """Cumulative even-pace times at every multiple of every_km, then the finish.

    Each row is (km, seconds) with seconds rounded half up. Multiples equal
    to or beyond the distance are skipped; the last row is always
    (distance_km, target_seconds). Raises ValueError if every_km or
    distance_km is not positive.
    """
    if every_km <= 0 or distance_km <= 0:
        raise ValueError("distances must be positive")
    rows: list[tuple[float, int]] = []
    count = 1
    while every_km * count < distance_km:
        km = every_km * count
        rows.append((km, int(_half_up(target_seconds * km / distance_km))))
        count += 1
    rows.append((distance_km, target_seconds))
    return rows


def negative_split(target_seconds: int, difference_seconds: int) -> tuple[float, float]:
    """Split a target into (first half, second half), the second faster.

    The halves differ by difference_seconds and add up to target_seconds.
    Raises ValueError if the difference is negative or not smaller than
    the target.
    """
    if difference_seconds < 0 or difference_seconds >= target_seconds:
        raise ValueError("difference must be 0 <= d < target")
    first = (target_seconds + difference_seconds) / 2
    return first, target_seconds - first


class PaceTracker:
    """Compares checkpoint times against an even-pace target."""

    def __init__(self, target_seconds: int, distance_km: float = MARATHON_KM) -> None:
        if target_seconds <= 0 or distance_km <= 0:
            raise ValueError("target and distance must be positive")
        self.target_seconds = target_seconds
        self.distance_km = distance_km
        self.checkpoints: list[tuple[float, int]] = []

    def record(self, km: float, elapsed: int) -> None:
        """Add a checkpoint.

        km must be greater than the previous checkpoint (0 at the start)
        and at most the race distance; elapsed must be greater than the
        previous elapsed time. Raises ValueError otherwise.
        """
        last_km, last_elapsed = self.checkpoints[-1] if self.checkpoints else (0.0, 0)
        if not last_km < km <= self.distance_km:
            raise ValueError("checkpoint distance out of order")
        if elapsed <= last_elapsed:
            raise ValueError("checkpoint time out of order")
        self.checkpoints.append((km, elapsed))

    def ahead_by(self) -> float:
        """Seconds ahead of even pace at the last checkpoint (negative = behind).

        Rounded half up to 0.1 s; 0.0 before the first checkpoint.
        """
        if not self.checkpoints:
            return 0.0
        km, elapsed = self.checkpoints[-1]
        expected = self.target_seconds * km / self.distance_km
        return _half_up(expected - elapsed, 1)

    def projected_finish(self) -> int | None:
        """Finish time if the average pace so far holds, rounded half up; None if empty."""
        if not self.checkpoints:
            return None
        km, elapsed = self.checkpoints[-1]
        return int(_half_up(elapsed / km * self.distance_km))

    def last_split_pace(self) -> float | None:
        """Seconds per km over the most recent segment (from the start for the
        first checkpoint), rounded half up to 0.1 s; None if empty."""
        if not self.checkpoints:
            return None
        km, elapsed = self.checkpoints[-1]
        prev_km, prev_elapsed = self.checkpoints[-2] if len(self.checkpoints) > 1 else (0.0, 0)
        return pace_per_km(elapsed - prev_elapsed, km - prev_km)
