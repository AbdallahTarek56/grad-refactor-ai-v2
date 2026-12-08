"""Swim meet heat seeding: seed times, centre-out lane order and heat building.

Times are integer hundredths of a second. A swimmer with no time ("NT")
has seed None and is seeded after every timed swimmer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def parse_seed_time(text: str) -> int | None:
    """Parse "1:02.35", "58.1", "58" or "NT" into hundredths.

    "NT" (any case) gives None. Up to two decimal places are allowed and
    one decimal means tenths ("58.1" -> 5810). With a minutes part the
    seconds must be below 60. Whitespace around the text is ignored.
    Raises ValueError for anything else.
    """
    cleaned = text.strip().upper()
    if cleaned == "NT":
        return None
    minutes = 0
    if ":" in cleaned:
        minute_text, cleaned = cleaned.split(":", 1)
        if not minute_text.isdigit():
            raise ValueError(f"bad time {text!r}")
        minutes = int(minute_text)
    whole, _, fraction = cleaned.partition(".")
    if not whole.isdigit() or len(fraction) > 2 or (fraction and not fraction.isdigit()):
        raise ValueError(f"bad time {text!r}")
    seconds = int(whole)
    if minutes and seconds >= 60:
        raise ValueError(f"bad time {text!r}")
    hundredths = int(fraction.ljust(2, "0")) if fraction else 0
    return (minutes * 60 + seconds) * 100 + hundredths


def format_hundredths(value: int | None) -> str:
    """Format hundredths as "M:SS.hh" from one minute up, else "S.hh"; None -> "NT"."""
    if value is None:
        return "NT"
    minutes, rest = divmod(value, 6000)
    seconds, hundredths = divmod(rest, 100)
    if minutes:
        return f"{minutes}:{seconds:02d}.{hundredths:02d}"
    return f"{seconds}.{hundredths:02d}"


def lane_order(lanes: int) -> list[int]:
    """Lanes in the order they are given to swimmers, fastest first.

    Starts at the centre lane (lanes + 1) // 2 and alternates outward,
    right side first: 8 lanes -> [4, 5, 3, 6, 2, 7, 1, 8], 5 lanes ->
    [3, 4, 2, 5, 1]. Raises ValueError for fewer than 1 lane.
    """
    if lanes < 1:
        raise ValueError("need at least one lane")
    centre = (lanes + 1) // 2
    order = [centre]
    step = 1
    while len(order) < lanes:
        for lane in (centre + step, centre - step):
            if 1 <= lane <= lanes:
                order.append(lane)
        step += 1
    return order


@dataclass
class Entry:
    name: str
    team: str
    seed: int | None


def seed_key(entry: Entry) -> tuple[bool, int, str]:
    """Sort key: timed swimmers by time ascending, then NT; ties by name, case-insensitive."""
    return entry.seed is None, entry.seed or 0, entry.name.casefold()


def heat_sizes(count: int, lanes: int, min_first_heat: int = 3) -> list[int]:
    """How many swimmers go in each heat, slowest (first) heat first.

    All heats are full except the first. If there are at least two heats
    and the first would hold fewer than min_first_heat swimmers, swimmers
    are moved into it from the second heat until it holds that many.
    0 swimmers gives []. Raises ValueError for fewer than 1 lane.
    """
    if lanes < 1:
        raise ValueError("need at least one lane")
    if count == 0:
        return []
    heats = math.ceil(count / lanes)
    sizes = [lanes] * heats
    sizes[0] = count - lanes * (heats - 1)
    if heats >= 2 and sizes[0] < min_first_heat:
        moved = min(min_first_heat, lanes) - sizes[0]
        sizes[0] += moved
        sizes[1] -= moved
    return sizes


def seed_heats(entries: list[Entry], lanes: int) -> list[dict[int, str]]:
    """Build heats as {lane: swimmer name}, slowest heat first.

    The fastest swimmers fill the last heat, the next fastest the heat
    before it, and so on (sizes from heat_sizes). Within a heat the
    fastest swimmer gets the first lane of lane_order, the next fastest
    the second, etc. The input list is not modified.
    """
    ranked = sorted(entries, key=seed_key)
    sizes = heat_sizes(len(ranked), lanes)
    order = lane_order(lanes)
    heats: list[dict[int, str]] = []
    position = 0
    for size in reversed(sizes):
        group = ranked[position:position + size]
        heats.append({order[i]: swimmer.name for i, swimmer in enumerate(group)})
        position += size
    heats.reverse()
    return heats


class MeetEvent:
    """Entries for one event; swimmer names are unique ignoring case."""

    def __init__(self, title: str, lanes: int = 8) -> None:
        self.title = title
        self.lanes = lanes
        self.entries: dict[str, Entry] = {}

    def add(self, name: str, team: str, seed_text: str) -> Entry:
        """Enter a swimmer. Raises ValueError for a duplicate name or a bad time."""
        key = name.strip().casefold()
        if key in self.entries:
            raise ValueError(f"{name} is already entered")
        entry = Entry(name.strip(), team, parse_seed_time(seed_text))
        self.entries[key] = entry
        return entry

    def withdraw(self, name: str) -> bool:
        """Remove a swimmer (case-insensitive); return False if not entered."""
        return self.entries.pop(name.strip().casefold(), None) is not None

    def team_counts(self) -> dict[str, int]:
        """Number of entries per team, keys sorted alphabetically."""
        counts: dict[str, int] = {}
        for entry in self.entries.values():
            counts[entry.team] = counts.get(entry.team, 0) + 1
        return dict(sorted(counts.items()))

    def heats(self) -> list[dict[int, str]]:
        """seed_heats over the current entries with this event's lane count."""
        return seed_heats(list(self.entries.values()), self.lanes)
