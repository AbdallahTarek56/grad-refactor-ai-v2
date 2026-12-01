"""Fixed-time traffic signal plan: phases, clearance intervals and timing queries.

Durations are whole seconds; simulation time t is seconds since midnight
(or any common origin) and is passed in by the caller.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MIN_GREEN = 5
YELLOW_MIN = 3
YELLOW_MAX = 6


def yellow_duration(speed_kmh: float, reaction_s: float = 1.0, decel: float = 3.0) -> float:
    """Recommended yellow time in seconds for an approach speed.

    Uses reaction_s + v / (2 * decel) with v in metres per second
    (speed_kmh / 3.6) and decel in m/s^2. The value is rounded UP to the
    next half second and then clamped to 3.0..6.0 inclusive. Raises
    ValueError when speed_kmh or decel is not positive.
    """
    if speed_kmh <= 0 or decel <= 0:
        raise ValueError("speed and deceleration must be positive")
    speed_ms = speed_kmh / 3.6
    raw = reaction_s + speed_ms / (2 * decel)
    rounded = math.ceil(raw * 2) / 2
    return min(float(YELLOW_MAX), max(float(YELLOW_MIN), rounded))


@dataclass
class Phase:
    name: str
    green: int
    yellow: int
    all_red: int = 0

    def __post_init__(self) -> None:
        if self.green < MIN_GREEN:
            raise ValueError(f"green must be at least {MIN_GREEN}s")
        if not YELLOW_MIN <= self.yellow <= YELLOW_MAX:
            raise ValueError(f"yellow must be {YELLOW_MIN}-{YELLOW_MAX}s")
        if self.all_red < 0:
            raise ValueError("all-red cannot be negative")

    @property
    def duration(self) -> int:
        return self.green + self.yellow + self.all_red


class SignalPlan:
    """Phases run in list order and the cycle repeats; `offset` shifts its start."""

    def __init__(self, phases: list[Phase], offset: int = 0) -> None:
        if not phases:
            raise ValueError("a plan needs at least one phase")
        names = [p.name.casefold() for p in phases]
        if len(set(names)) != len(names):
            raise ValueError("phase names must be unique")
        self.phases = phases
        self.offset = offset

    def _find(self, name: str) -> int:
        wanted = name.casefold()
        for index, phase in enumerate(self.phases):
            if phase.name.casefold() == wanted:
                return index
        raise KeyError(name)

    def cycle_length(self) -> int:
        """Return the total of green, yellow and all-red over all phases."""
        return sum(phase.duration for phase in self.phases)

    def state_at(self, t: int) -> tuple[str, str, int]:
        """Return (phase name, colour, seconds left in that colour) at time t.

        Colour is "green", "yellow" or "all_red". Each interval is half open:
        a 30 s green covers cycle positions 0..29, so at position 30 the
        yellow starts with its full duration left. Raises ValueError for a
        negative t.
        """
        if t < 0:
            raise ValueError("time cannot be negative")
        position = (t - self.offset) % self.cycle_length()
        for phase in self.phases:
            if position < phase.green:
                return phase.name, "green", phase.green - position
            position -= phase.green
            if position < phase.yellow:
                return phase.name, "yellow", phase.yellow - position
            position -= phase.yellow
            if position < phase.all_red:
                return phase.name, "all_red", phase.all_red - position
            position -= phase.all_red
        raise AssertionError("position outside cycle")

    def green_split(self, name: str) -> float:
        """Return the phase's green as a percentage of the cycle, 1 decimal.

        Names match case-insensitively; KeyError for an unknown phase.
        """
        phase = self.phases[self._find(name)]
        return round(100 * phase.green / self.cycle_length(), 1)

    def wait_for_green(self, name: str, t: int) -> int:
        """Return seconds from t until the phase's green next starts.

        Returns 0 if that phase is green at t. Names match
        case-insensitively; KeyError for an unknown phase.
        """
        index = self._find(name)
        start = sum(p.duration for p in self.phases[:index])
        cycle = self.cycle_length()
        position = (t - self.offset) % cycle
        if start <= position < start + self.phases[index].green:
            return 0
        return (start - position) % cycle

    def extend_green(self, name: str, seconds: int, max_cycle: int = 120) -> int:
        """Lengthen a phase's green by `seconds` and return the new cycle length.

        A resulting cycle equal to max_cycle is allowed. Raises ValueError
        (leaving the plan unchanged) if seconds is not positive or the cycle
        would exceed max_cycle; KeyError for an unknown phase.
        """
        if seconds <= 0:
            raise ValueError("extension must be positive")
        phase = self.phases[self._find(name)]
        if self.cycle_length() + seconds > max_cycle:
            raise ValueError("cycle would be too long")
        phase.green += seconds
        return self.cycle_length()


def parse_plan(text: str, offset: int = 0) -> SignalPlan:
    """Build a plan from text like "NS:30/4/2, EW:25/4".

    Each comma-separated item is name:green/yellow[/all_red]; a missing
    all-red means 0. Whitespace is ignored around items, names and numbers.
    Raises ValueError for a malformed item or invalid durations.
    """
    phases = []
    for item in text.split(","):
        if ":" not in item:
            raise ValueError(f"bad phase {item!r}")
        name, timing = item.split(":", 1)
        parts = timing.split("/")
        if len(parts) not in (2, 3):
            raise ValueError(f"bad timing {timing!r}")
        try:
            numbers = [int(part) for part in parts]
        except ValueError:
            raise ValueError(f"bad timing {timing!r}") from None
        phases.append(Phase(name.strip(), *numbers))
    return SignalPlan(phases, offset)
