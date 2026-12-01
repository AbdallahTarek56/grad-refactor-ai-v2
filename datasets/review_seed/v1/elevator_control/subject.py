"""Single-car elevator controller using the LOOK strategy.

The car keeps moving in its current direction while there are requests
ahead of it, then turns around. Time is simulated one floor per step().
"""

from __future__ import annotations

from dataclasses import dataclass, field

UP = "up"
DOWN = "down"
IDLE = "idle"


def parse_panel(text: str) -> list[int]:
    """Parse a comma-separated list of floor labels into floor numbers.

    "G" is floor 0, "B1", "B2", ... are -1, -2, ...; plain integers are
    themselves. Labels are case-insensitive and surrounding whitespace is
    ignored; empty items are skipped, so "" gives []. Duplicates are
    dropped, keeping the first occurrence. Raises ValueError for any
    other label, including "B0".
    """
    floors: list[int] = []
    for raw in text.split(","):
        label = raw.strip().upper()
        if not label:
            continue
        if label == "G":
            floor = 0
        elif label.startswith("B") and label[1:].isdigit():
            depth = int(label[1:])
            if depth == 0:
                raise ValueError("basement levels start at B1")
            floor = -depth
        else:
            try:
                floor = int(label)
            except ValueError:
                raise ValueError(f"unknown floor label {raw!r}") from None
        if floor not in floors:
            floors.append(floor)
    return floors


def travel_time(start: int, stops: list[int], seconds_per_floor: float = 2.0,
                door_seconds: float = 5.0) -> float:
    """Return seconds to visit `stops` in the given order from `start`.

    Each floor travelled costs seconds_per_floor and each stop costs
    door_seconds (even a stop at the floor the car is already on). The
    result is rounded to 1 decimal place. An empty stop list gives 0.0.
    Raises ValueError if either duration is negative.
    """
    if seconds_per_floor < 0 or door_seconds < 0:
        raise ValueError("durations cannot be negative")
    floors_moved = 0
    position = start
    for stop in stops:
        floors_moved += abs(stop - position)
        position = stop
    return round(floors_moved * seconds_per_floor + len(stops) * door_seconds, 1)


@dataclass
class Elevator:
    """A car serving floors lowest..highest (both inclusive)."""

    lowest: int
    highest: int
    floor: int = 0
    direction: str = IDLE
    requests: set[int] = field(default_factory=set)
    served: list[int] = field(default_factory=list)
    moves: int = 0

    def __post_init__(self) -> None:
        if self.lowest >= self.highest:
            raise ValueError("lowest floor must be below highest floor")
        if not self.lowest <= self.floor <= self.highest:
            raise ValueError("car starts outside the shaft")

    def request(self, floor: int) -> bool:
        """Add a stop request.

        Returns True when the request is new, False when it is already
        pending or the car is standing at that floor. Raises ValueError if
        the floor is outside lowest..highest (inclusive).
        """
        if not self.lowest <= floor <= self.highest:
            raise ValueError(f"floor {floor} is not served")
        if floor == self.floor or floor in self.requests:
            return False
        self.requests.add(floor)
        return True

    def next_stop(self) -> int | None:
        """Return the floor the car is heading to, or None with no requests.

        Moving up: the nearest request above, else the highest below.
        Moving down: the nearest request below, else the lowest above.
        Idle: the nearest request; on a distance tie the lower floor wins.
        """
        if not self.requests:
            return None
        above = [f for f in self.requests if f > self.floor]
        below = [f for f in self.requests if f < self.floor]
        if self.direction == UP:
            return min(above) if above else max(below)
        if self.direction == DOWN:
            return max(below) if below else min(above)
        return min(self.requests, key=lambda f: (abs(f - self.floor), f))

    def step(self) -> int:
        """Move one floor toward next_stop() and return the new floor.

        Arriving at a requested floor clears that request and appends it
        to `served`; when nothing is left the car becomes idle. With no
        requests the car stays put, becomes idle and `moves` is unchanged.
        """
        target = self.next_stop()
        if target is None:
            self.direction = IDLE
            return self.floor
        self.direction = UP if target > self.floor else DOWN
        self.floor += 1 if self.direction == UP else -1
        self.moves += 1
        if self.floor in self.requests:
            self.requests.discard(self.floor)
            self.served.append(self.floor)
            if not self.requests:
                self.direction = IDLE
        return self.floor

    def run_until_idle(self, max_steps: int = 100) -> list[int]:
        """Step until no requests remain; return floors served in this run.

        Raises RuntimeError if requests remain after max_steps steps.
        """
        start = len(self.served)
        steps = 0
        while self.requests:
            if steps >= max_steps:
                raise RuntimeError("elevator did not settle")
            self.step()
            steps += 1
        return self.served[start:]
