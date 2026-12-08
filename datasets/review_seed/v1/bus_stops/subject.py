"""Bus route stop distances, travel times and fare zones."""

from __future__ import annotations

import math
from dataclasses import dataclass

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance in km between two points, rounded to 3 decimals.

    Latitudes must be within -90..90 and longitudes within -180..180 (inclusive),
    otherwise ValueError.
    """
    for lat in (lat1, lat2):
        if not -90 <= lat <= 90:
            raise ValueError(f"latitude out of range: {lat}")
    for lon in (lon1, lon2):
        if not -180 <= lon <= 180:
            raise ValueError(f"longitude out of range: {lon}")
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return round(2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a)), 3)


def fare_zones(km: float, zone_km: float = 3.0) -> int:
    """Return the number of fare zones for a ride: ceil(km / zone_km), at least 1.

    A ride of exactly 3 km is 1 zone and 3.001 km is 2. Negative km or a
    non-positive zone size raise ValueError.
    """
    if km < 0 or zone_km <= 0:
        raise ValueError("km must be >= 0 and zone_km > 0")
    return max(1, math.ceil(round(km / zone_km, 9)))


@dataclass(frozen=True)
class Stop:
    code: str
    name: str
    lat: float
    lon: float


class Route:
    """Ordered stops of one bus line; buses only run from earlier to later stops."""

    def __init__(self, number: str, stops: list[Stop] | None = None) -> None:
        self.number = number
        self.stops: list[Stop] = []
        for stop in stops or []:
            self.add_stop(stop)

    def add_stop(self, stop: Stop) -> int:
        """Append a stop and return its index; a code already on the route (case-insensitive) raises ValueError."""
        if any(s.code.upper() == stop.code.upper() for s in self.stops):
            raise ValueError(f"stop {stop.code} already on route {self.number}")
        self.stops.append(stop)
        return len(self.stops) - 1

    def stop_index(self, code: str) -> int:
        """Return the position of a stop by code, case-insensitive; KeyError if not on the route."""
        for index, stop in enumerate(self.stops):
            if stop.code.upper() == code.upper():
                return index
        raise KeyError(code)

    def segment_km(self) -> list[float]:
        """Return the distance of each hop between neighbouring stops, in route order (empty for < 2 stops)."""
        return [
            haversine_km(a.lat, a.lon, b.lat, b.lon) for a, b in zip(self.stops, self.stops[1:])
        ]

    def cumulative_km(self) -> list[float]:
        """Return the distance from the first stop to each stop; the first entry is 0.0. Rounded to 3 decimals."""
        if not self.stops:
            return []
        totals = [0.0]
        for hop in self.segment_km():
            totals.append(round(totals[-1] + hop, 3))
        return totals

    def distance_between(self, start: str, end: str) -> float:
        """Return km travelled from stop `start` to stop `end` along the route.

        The same stop gives 0.0. An `end` before `start` raises ValueError because
        the bus does not run backwards. Unknown codes raise KeyError.
        """
        first, last = self.stop_index(start), self.stop_index(end)
        if last < first:
            raise ValueError("end stop comes before start stop")
        totals = self.cumulative_km()
        return round(totals[last] - totals[first], 3)

    def travel_minutes(self, start: str, end: str, speed_kmh: float = 20.0, dwell_seconds: int = 30) -> int:
        """Return the ride time in whole minutes, rounded up.

        Driving time is distance / speed; the bus also waits dwell_seconds at every
        stop strictly between start and end. A speed of 0 or less raises ValueError.
        """
        if speed_kmh <= 0:
            raise ValueError("speed must be positive")
        km = self.distance_between(start, end)
        between = max(0, self.stop_index(end) - self.stop_index(start) - 1)
        seconds = km / speed_kmh * 3600 + between * dwell_seconds
        return math.ceil(round(seconds, 6) / 60)

    def nearest_stop(self, lat: float, lon: float) -> tuple[str, float]:
        """Return (code, km) of the stop closest to a point; the earlier stop wins a tie.

        Raises ValueError on a route without stops.
        """
        if not self.stops:
            raise ValueError("route has no stops")
        best_code, best_km = "", math.inf
        for stop in self.stops:
            km = haversine_km(lat, lon, stop.lat, stop.lon)
            if km < best_km:
                best_code, best_km = stop.code, km
        return best_code, best_km

    def longest_hop(self) -> tuple[str, str, float] | None:
        """Return (from code, to code, km) of the longest hop; the first one wins a tie. None for < 2 stops."""
        hops = self.segment_km()
        if not hops:
            return None
        index = max(range(len(hops)), key=lambda i: (hops[i], -i))
        return self.stops[index].code, self.stops[index + 1].code, hops[index]
