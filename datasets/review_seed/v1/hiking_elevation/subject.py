"""Hiking track analysis: elevation gain and loss, grades and time estimates."""

from __future__ import annotations

import math

Point = tuple[float, float]  # (distance from start in km, elevation in m)


def parse_track(text: str) -> list[Point]:
    """Parse lines of "km,elevation" into points.

    Blank lines and lines starting with "#" are skipped; spaces around values are
    allowed. Distances must never decrease (equal is allowed). A malformed line
    or a decreasing distance raises ValueError naming the 1-based line number.
    """
    points: list[Point] = []
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            km_text, elevation_text = stripped.split(",")
            point = (float(km_text), float(elevation_text))
        except ValueError:
            raise ValueError(f"line {number}: cannot parse {line!r}") from None
        if points and point[0] < points[-1][0]:
            raise ValueError(f"line {number}: distance goes backwards")
        points.append(point)
    return points


def gain_loss(points: list[Point], threshold: float = 0.0) -> tuple[float, float]:
    """Return (total ascent, total descent) in meters, each rounded to 1 decimal.

    A reference elevation starts at the first point. A rise or drop from the
    reference counts once it reaches `threshold` meters (inclusive); the
    reference then moves to the current point. Smaller wobbles are ignored, which
    filters GPS noise. With threshold 0 every change counts. Fewer than two points
    give (0.0, 0.0).
    """
    if not points:
        return 0.0, 0.0
    gain = loss = 0.0
    reference = points[0][1]
    for _, elevation in points[1:]:
        diff = elevation - reference
        if diff > 0 and diff >= threshold:
            gain += diff
            reference = elevation
        elif diff < 0 and -diff >= threshold:
            loss -= diff
            reference = elevation
    return round(gain, 1), round(loss, 1)


def grade_pct(rise_m: float, run_km: float) -> float:
    """Return the slope in percent, rise / (run in meters) * 100, rounded to 1 decimal; run 0 raises ValueError."""
    if run_km == 0:
        raise ValueError("run cannot be zero")
    return round(rise_m / (run_km * 1000) * 100, 1)


def steepest_climb(points: list[Point]) -> tuple[float, float, float] | None:
    """Return (start km, end km, grade %) of the steepest uphill segment between neighbouring points.

    Segments with no horizontal distance are skipped. The first segment wins a
    tie. None when no segment climbs.
    """
    best: tuple[float, float, float] | None = None
    for (km0, el0), (km1, el1) in zip(points, points[1:]):
        if km1 == km0 or el1 <= el0:
            continue
        grade = grade_pct(el1 - el0, km1 - km0)
        if best is None or grade > best[2]:
            best = (km0, km1, grade)
    return best


def naismith_minutes(distance_km: float, ascent_m: float, pace_kmh: float = 5.0) -> int:
    """Return walking time by Naismith's rule in whole minutes, rounded up.

    Time is distance / pace plus 10 minutes per 100 m of ascent. A pace of 0 or
    less, or negative distance or ascent, raises ValueError.
    """
    if pace_kmh <= 0 or distance_km < 0 or ascent_m < 0:
        raise ValueError("pace must be positive, distance and ascent not negative")
    minutes = distance_km / pace_kmh * 60 + ascent_m / 100 * 10
    return math.ceil(round(minutes, 6))


def km_splits(points: list[Point]) -> list[tuple[int, float, float]]:
    """Return (km number, ascent, descent) for each whole kilometer, counting every change.

    A segment belongs to the kilometer its start lies in (km 0 covers 0 up to but
    not including 1). Only kilometers that contain a segment start are listed,
    in ascending order. Values are rounded to 1 decimal.
    """
    splits: dict[int, list[float]] = {}
    for (km0, el0), (_, el1) in zip(points, points[1:]):
        bucket = splits.setdefault(math.floor(km0), [0.0, 0.0])
        if el1 > el0:
            bucket[0] += el1 - el0
        else:
            bucket[1] += el0 - el1
    return [(km, round(up, 1), round(down, 1)) for km, (up, down) in sorted(splits.items())]


def elevation_extremes(points: list[Point]) -> tuple[Point, Point]:
    """Return (highest point, lowest point); the earliest point wins a tie. Empty input raises ValueError."""
    if not points:
        raise ValueError("no points")
    highest = lowest = points[0]
    for point in points[1:]:
        if point[1] > highest[1]:
            highest = point
        if point[1] < lowest[1]:
            lowest = point
    return highest, lowest


class HikeLog:
    """Completed hikes by name with season totals."""

    def __init__(self, threshold: float = 3.0) -> None:
        self.threshold = threshold
        self.hikes: dict[str, list[Point]] = {}

    def add(self, name: str, points: list[Point]) -> float:
        """Store a hike and return its length in km (last minus first distance, 0.0 for < 2 points).

        Names are trimmed; an empty name or one already logged raises ValueError.
        """
        key = name.strip()
        if not key or key in self.hikes:
            raise ValueError(f"bad or duplicate hike name: {name!r}")
        self.hikes[key] = list(points)
        return self.length_km(key)

    def length_km(self, name: str) -> float:
        """Return a hike's length in km rounded to 2 decimals; KeyError for an unknown hike."""
        points = self.hikes[name]
        if len(points) < 2:
            return 0.0
        return round(points[-1][0] - points[0][0], 2)

    def totals(self) -> tuple[float, float, float]:
        """Return (km, ascent, descent) summed over all hikes, ascent/descent using the log's threshold."""
        km = ascent = descent = 0.0
        for name, points in self.hikes.items():
            up, down = gain_loss(points, self.threshold)
            km += self.length_km(name)
            ascent += up
            descent += down
        return round(km, 2), round(ascent, 1), round(descent, 1)

    def hardest(self, count: int = 3) -> list[tuple[str, int]]:
        """Return up to `count` (name, Naismith minutes), longest first, ties by name."""
        scored = [
            (name, naismith_minutes(self.length_km(name), gain_loss(points, self.threshold)[0]))
            for name, points in self.hikes.items()
        ]
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:count]
