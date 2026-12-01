"""Car pool seat matching on a lettered zone grid ("B4" style zones)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime


def parse_zone(zone: str) -> tuple[int, int]:
    """Return (column, row) for a zone like "c12": column letter A=0, row number as written.

    Case-insensitive, whitespace trimmed. Raises ValueError when there is no single
    leading letter followed by a whole number of at least 1.
    """
    text = zone.strip().upper()
    if len(text) < 2 or not text[0].isalpha() or not text[1:].isdigit():
        raise ValueError(f"bad zone: {zone!r}")
    row = int(text[1:])
    if row < 1:
        raise ValueError(f"bad zone: {zone!r}")
    return ord(text[0]) - ord("A"), row


def zone_distance(a: str, b: str) -> int:
    """Return grid steps between two zones (sum of column and row differences)."""
    col_a, row_a = parse_zone(a)
    col_b, row_b = parse_zone(b)
    return abs(col_a - col_b) + abs(row_a - row_b)


@dataclass(frozen=True)
class Rider:
    name: str
    zone: str
    earliest: datetime
    latest: datetime


@dataclass
class Driver:
    name: str
    zone: str
    depart: datetime
    seats: int
    riders: list[str] = field(default_factory=list)

    def free_seats(self) -> int:
        """Return seats not yet taken (seats minus booked riders)."""
        return self.seats - len(self.riders)

    def add_rider(self, rider: Rider) -> None:
        """Book a rider; raises ValueError when the car is full or the rider is already booked."""
        if rider.name in self.riders:
            raise ValueError(f"{rider.name} already rides with {self.name}")
        if self.free_seats() <= 0:
            raise ValueError(f"{self.name} has no free seats")
        self.riders.append(rider.name)

    def remove_rider(self, name: str) -> bool:
        """Remove a booked rider by name; return False when the rider was not booked."""
        if name not in self.riders:
            return False
        self.riders.remove(name)
        return True


def time_fits(driver: Driver, rider: Rider) -> bool:
    """Return True when the driver leaves within the rider's window, both ends inclusive."""
    return rider.earliest <= driver.depart <= rider.latest


def candidates(rider: Rider, drivers: list[Driver], max_distance: int = 2) -> list[Driver]:
    """Return drivers that can take the rider, best first.

    A driver qualifies with at least one free seat, a fitting departure time and a
    zone distance of at most max_distance. Order: distance ascending, then
    departure closest after the rider's earliest time, then driver name.
    """
    fitting = []
    for driver in drivers:
        if driver.free_seats() <= 0 or not time_fits(driver, rider):
            continue
        distance = zone_distance(driver.zone, rider.zone)
        if distance <= max_distance:
            wait = (driver.depart - rider.earliest).total_seconds()
            fitting.append((distance, wait, driver.name, driver))
    fitting.sort(key=lambda item: item[:3])
    return [item[3] for item in fitting]


def match_all(drivers: list[Driver], riders: list[Rider], max_distance: int = 2) -> dict[str, str | None]:
    """Book every rider into the best candidate car and return rider name -> driver name (or None).

    Riders are served by earliest time, then name, so early riders pick first.
    Drivers are changed in place.
    """
    result: dict[str, str | None] = {}
    for rider in sorted(riders, key=lambda r: (r.earliest, r.name)):
        options = candidates(rider, drivers, max_distance)
        if options:
            options[0].add_rider(rider)
            result[rider.name] = options[0].name
        else:
            result[rider.name] = None
    return result


def occupancy_pct(drivers: list[Driver]) -> float:
    """Return booked seats / offered seats as a percent rounded to 1 decimal (0.0 with no seats)."""
    offered = sum(d.seats for d in drivers)
    if offered == 0:
        return 0.0
    booked = sum(len(d.riders) for d in drivers)
    return round(100 * booked / offered, 1)


def cost_share(total_cost: float, driver: Driver) -> float:
    """Return each person's share of a trip cost, the driver included.

    The cost is split evenly over riders + 1 and rounded up to the next cent so
    the shares never add up to less than the cost. Negative cost raises ValueError.
    """
    if total_cost < 0:
        raise ValueError("cost cannot be negative")
    people = len(driver.riders) + 1
    return math.ceil(round(total_cost * 100 / people, 6)) / 100
