"""Flight connection checker: minimum and maximum layover rules per airport."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

KINDS = ("domestic", "international")
DEFAULT_MINIMUMS = {"domestic": 45, "international": 90}
MAX_LAYOVER_MINUTES = 24 * 60


@dataclass(frozen=True)
class Leg:
    """One flight; times are local clock times with the UTC offset (in minutes) of each airport."""

    flight: str
    origin: str
    destination: str
    departs: datetime
    arrives: datetime
    origin_offset: int = 0
    destination_offset: int = 0
    international: bool = False


def to_utc(local: datetime, offset_minutes: int) -> datetime:
    """Return the UTC time for a local time at UTC+offset_minutes (UTC = local - offset)."""
    return local - timedelta(minutes=offset_minutes)


def flight_minutes(leg: Leg) -> int:
    """Return the leg's air time in whole minutes using UTC times.

    Raises ValueError when the arrival is not after the departure.
    """
    start = to_utc(leg.departs, leg.origin_offset)
    end = to_utc(leg.arrives, leg.destination_offset)
    if end <= start:
        raise ValueError(f"{leg.flight} arrives before it departs")
    return int((end - start).total_seconds() // 60)


def connection_kind(inbound: Leg, outbound: Leg) -> str:
    """Return "international" when either leg is international, otherwise "domestic"."""
    return "international" if inbound.international or outbound.international else "domestic"


def layover_minutes(inbound: Leg, outbound: Leg) -> int:
    """Return minutes on the ground between two legs (outbound departure minus inbound arrival, in UTC).

    The inbound destination and outbound origin must be the same airport
    (case-insensitive), otherwise ValueError. The result may be negative.
    """
    if inbound.destination.upper() != outbound.origin.upper():
        raise ValueError(f"{inbound.flight} lands at {inbound.destination}, {outbound.flight} leaves {outbound.origin}")
    landed = to_utc(inbound.arrives, inbound.destination_offset)
    leaves = to_utc(outbound.departs, outbound.origin_offset)
    return int((leaves - landed).total_seconds() // 60)


class ConnectionRules:
    """Minimum connection times by airport and kind, with global defaults."""

    def __init__(self, defaults: dict[str, int] | None = None, max_layover: int = MAX_LAYOVER_MINUTES) -> None:
        self.defaults = dict(DEFAULT_MINIMUMS if defaults is None else defaults)
        self.max_layover = max_layover
        self.overrides: dict[tuple[str, str], int] = {}

    def set_minimum(self, airport: str, kind: str, minutes: int) -> None:
        """Set an airport-specific minimum; the code is upper-cased. Bad kind or negative minutes raise ValueError."""
        if kind not in KINDS:
            raise ValueError(f"unknown kind: {kind!r}")
        if minutes < 0:
            raise ValueError("minutes cannot be negative")
        self.overrides[(airport.upper(), kind)] = minutes

    def minimum_for(self, airport: str, kind: str) -> int:
        """Return the minimum connection minutes for an airport and kind (override first, else default).

        Raises ValueError for an unknown kind.
        """
        if kind not in KINDS:
            raise ValueError(f"unknown kind: {kind!r}")
        return self.overrides.get((airport.upper(), kind), self.defaults[kind])


def check_itinerary(legs: list[Leg], rules: ConnectionRules) -> list[str]:
    """Return problems found in an itinerary, in leg order; an empty list means it is fine.

    For each pair of neighbouring legs it reports "break at N" when airports do
    not match (N is the 1-based index of the later leg), "short at AAA: X < Y"
    when the layover is below the minimum (exactly the minimum is fine) and
    "long at AAA: X > Y" when it is above the rules' maximum.
    """
    problems = []
    for index in range(1, len(legs)):
        inbound, outbound = legs[index - 1], legs[index]
        try:
            ground = layover_minutes(inbound, outbound)
        except ValueError:
            problems.append(f"break at {index + 1}")
            continue
        airport = outbound.origin.upper()
        minimum = rules.minimum_for(airport, connection_kind(inbound, outbound))
        if ground < minimum:
            problems.append(f"short at {airport}: {ground} < {minimum}")
        elif ground > rules.max_layover:
            problems.append(f"long at {airport}: {ground} > {rules.max_layover}")
    return problems


def total_trip_minutes(legs: list[Leg]) -> int:
    """Return minutes from the first departure to the last arrival in UTC; 0 for no legs."""
    if not legs:
        return 0
    start = to_utc(legs[0].departs, legs[0].origin_offset)
    end = to_utc(legs[-1].arrives, legs[-1].destination_offset)
    return int((end - start).total_seconds() // 60)


def tightest_connection(legs: list[Leg], rules: ConnectionRules) -> tuple[str, int] | None:
    """Return (airport, slack) for the connection with the least spare time over its minimum.

    Slack is layover minus minimum and can be negative. The earliest connection
    wins a tie. Returns None with fewer than two legs.
    """
    best: tuple[str, int] | None = None
    for inbound, outbound in zip(legs, legs[1:]):
        airport = outbound.origin.upper()
        slack = layover_minutes(inbound, outbound) - rules.minimum_for(
            airport, connection_kind(inbound, outbound)
        )
        if best is None or slack < best[1]:
            best = (airport, slack)
    return best
