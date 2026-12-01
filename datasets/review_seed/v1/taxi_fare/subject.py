"""Taxi fare calculation with waiting time, a night surcharge and a minimum fare."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal

AIRPORT_FEE = 5.0


@dataclass(frozen=True)
class Tariff:
    base_fare: float = 3.50
    per_km: float = 1.80
    per_wait_minute: float = 0.40
    free_wait_minutes: float = 3.0
    minimum_fare: float = 7.00
    night_surcharge_pct: float = 25.0
    night_start: time = time(22, 0)
    night_end: time = time(6, 0)


def is_night(moment: datetime, tariff: Tariff | None = None) -> bool:
    """Return True when the clock time falls in the night window [night_start, night_end).

    The start is inclusive and the end exclusive. When night_start is later than
    night_end the window wraps past midnight.
    """
    t = tariff or Tariff()
    clock = moment.time()
    if t.night_start <= t.night_end:
        return t.night_start <= clock < t.night_end
    return clock >= t.night_start or clock < t.night_end


def round_to_step(amount: float, step: float = 0.05) -> float:
    """Round an amount to the nearest multiple of `step`, halves going up, using exact decimals.

    Raises ValueError when step is not positive.
    """
    if step <= 0:
        raise ValueError("step must be positive")
    units = (Decimal(str(amount)) / Decimal(str(step))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return float(units * Decimal(str(step)))


def waiting_charge(wait_minutes: float, tariff: Tariff | None = None) -> float:
    """Return the charge for waiting: minutes beyond free_wait_minutes times per_wait_minute, rounded to 2 decimals.

    Waiting up to and including the free minutes costs nothing. Negative minutes
    raise ValueError.
    """
    t = tariff or Tariff()
    if wait_minutes < 0:
        raise ValueError("wait cannot be negative")
    billable = max(0.0, wait_minutes - t.free_wait_minutes)
    return round(billable * t.per_wait_minute, 2)


def fare(
    distance_km: float,
    wait_minutes: float,
    pickup: datetime,
    tariff: Tariff | None = None,
    airport: bool = False,
) -> float:
    """Return the fare for a trip.

    base + distance * per_km + waiting_charge is raised by the night surcharge
    when the pickup is at night. The minimum fare then applies, then the airport
    fee is added (it is never surcharged), and the total is rounded to 0.05.
    Negative distance raises ValueError.
    """
    t = tariff or Tariff()
    if distance_km < 0:
        raise ValueError("distance cannot be negative")
    subtotal = t.base_fare + distance_km * t.per_km + waiting_charge(wait_minutes, t)
    if is_night(pickup, t):
        subtotal *= 1 + t.night_surcharge_pct / 100
    total = max(subtotal, t.minimum_fare)
    if airport:
        total += AIRPORT_FEE
    return round_to_step(total)


def split_fare(total: float, people: int) -> list[float]:
    """Split a fare into `people` shares in whole cents that add up exactly to the total.

    Leftover cents go one each to the first shares. people below 1 raises ValueError.
    """
    if people < 1:
        raise ValueError("need at least one person")
    cents = int(Decimal(str(total)) * 100)
    share, extra = divmod(cents, people)
    return [(share + (1 if i < extra else 0)) / 100 for i in range(people)]


@dataclass
class TripMeter:
    """Running meter for one trip."""

    pickup: datetime
    tariff: Tariff = field(default_factory=Tariff)
    distance_km: float = 0.0
    wait_minutes: float = 0.0
    stopped: bool = False

    def _check_running(self) -> None:
        if self.stopped:
            raise RuntimeError("meter already stopped")

    def drive(self, km: float) -> float:
        """Add driven kilometers and return the new distance total.

        Raises ValueError for negative km and RuntimeError after stop().
        """
        self._check_running()
        if km < 0:
            raise ValueError("km cannot be negative")
        self.distance_km += km
        return self.distance_km

    def wait(self, minutes: float) -> float:
        """Add waiting minutes and return the new waiting total (same errors as drive)."""
        self._check_running()
        if minutes < 0:
            raise ValueError("minutes cannot be negative")
        self.wait_minutes += minutes
        return self.wait_minutes

    def current_fare(self) -> float:
        """Return what the fare would be if the trip ended now."""
        return fare(self.distance_km, self.wait_minutes, self.pickup, self.tariff)

    def stop(self) -> float:
        """Stop the meter and return the final fare; stopping twice raises RuntimeError."""
        self._check_running()
        self.stopped = True
        return self.current_fare()
