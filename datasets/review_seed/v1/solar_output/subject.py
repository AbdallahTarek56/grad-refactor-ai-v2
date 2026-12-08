"""Solar panel output estimate from an hourly irradiance and temperature profile."""

from __future__ import annotations

from dataclasses import dataclass, field

STC_IRRADIANCE = 1000.0  # W/m2 at standard test conditions
STC_TEMP_C = 25.0
NOCT_C = 45.0

Hour = tuple[int, float, float]  # (hour of day, irradiance W/m2, ambient C)


@dataclass(frozen=True)
class PanelArray:
    panel_count: int
    watts_peak: float
    temp_coeff_pct: float = -0.4
    inverter_efficiency: float = 0.96
    inverter_limit_w: float | None = None

    @property
    def rated_w(self) -> float:
        """Return panel_count * watts_peak, the DC rating at standard test conditions."""
        return self.panel_count * self.watts_peak


def cell_temperature(ambient_c: float, irradiance: float, noct: float = NOCT_C) -> float:
    """Return estimated cell temperature in C: ambient + (noct - 20) / 800 * irradiance, rounded to 1 decimal."""
    return round(ambient_c + (noct - 20) / 800 * irradiance, 1)


def temperature_factor(cell_c: float, coeff_pct: float) -> float:
    """Return the output multiplier 1 + coeff_pct / 100 * (cell_c - 25), rounded to 4 decimals.

    With a negative coefficient a hot cell gives less than 1 and a cold cell more
    than 1. The factor never goes below 0.
    """
    return round(max(0.0, 1 + coeff_pct / 100 * (cell_c - STC_TEMP_C)), 4)


def _dc_power(array: PanelArray, irradiance: float, ambient_c: float) -> float:
    if irradiance < 0:
        raise ValueError("irradiance cannot be negative")
    factor = temperature_factor(cell_temperature(ambient_c, irradiance), array.temp_coeff_pct)
    return array.rated_w * irradiance / STC_IRRADIANCE * factor


def ac_power_w(array: PanelArray, irradiance: float, ambient_c: float) -> float:
    """Return AC watts for one moment, rounded to 1 decimal.

    DC power is rated_w * irradiance / 1000 * temperature factor; AC is DC times
    the inverter efficiency, capped at inverter_limit_w when one is set.
    Negative irradiance raises ValueError.
    """
    ac = _dc_power(array, irradiance, ambient_c) * array.inverter_efficiency
    if array.inverter_limit_w is not None:
        ac = min(ac, array.inverter_limit_w)
    return round(ac, 1)


def _check_hours(hourly: list[Hour]) -> None:
    seen = set()
    for hour, _, _ in hourly:
        if not 0 <= hour <= 23 or hour in seen:
            raise ValueError(f"bad or repeated hour: {hour}")
        seen.add(hour)


def daily_energy_kwh(array: PanelArray, hourly: list[Hour]) -> float:
    """Return the day's energy in kWh, each hour's AC power held for one full hour.

    Hours must be 0..23 and unique, otherwise ValueError. Empty input gives 0.0.
    The result is rounded to 3 decimals.
    """
    _check_hours(hourly)
    watt_hours = sum(ac_power_w(array, irr, amb) for _, irr, amb in hourly)
    return round(watt_hours / 1000, 3)


def apply_shading(hourly: list[Hour], start_hour: int, end_hour: int, remaining: float = 0.2) -> list[Hour]:
    """Return a new profile where hours in [start_hour, end_hour) keep only `remaining` of their irradiance.

    `remaining` must be within 0..1 inclusive, otherwise ValueError. The input
    list is not changed.
    """
    if not 0 <= remaining <= 1:
        raise ValueError("remaining must be between 0 and 1")
    shaded = []
    for hour, irr, amb in hourly:
        if start_hour <= hour < end_hour:
            irr = irr * remaining
        shaded.append((hour, irr, amb))
    return shaded


def clipped_hours(array: PanelArray, hourly: list[Hour]) -> list[int]:
    """Return hours, ascending, in which the inverter limit cut output (unclipped AC strictly above the limit).

    Without an inverter limit the list is empty.
    """
    if array.inverter_limit_w is None:
        return []
    hours = []
    for hour, irr, amb in hourly:
        if _dc_power(array, irr, amb) * array.inverter_efficiency > array.inverter_limit_w:
            hours.append(hour)
    return sorted(hours)


def peak_hour(array: PanelArray, hourly: list[Hour]) -> int | None:
    """Return the hour with the highest AC power; the earliest hour wins a tie.

    Returns None for an empty profile or when no hour produces power.
    """
    best_hour, best_power = None, 0.0
    for hour, irr, amb in sorted(hourly):
        power = ac_power_w(array, irr, amb)
        if power > best_power:
            best_hour, best_power = hour, power
    return best_hour


def specific_yield(array: PanelArray, energy_kwh: float) -> float:
    """Return kWh per installed kWp (energy / (rated_w / 1000)), rounded to 2 decimals; ValueError if rated_w is 0."""
    if array.rated_w <= 0:
        raise ValueError("array has no capacity")
    return round(energy_kwh / (array.rated_w / 1000), 2)


@dataclass
class ProductionLog:
    """Measured daily energy compared with the estimate."""

    tolerance_pct: float = 15.0
    days: dict[str, tuple[float, float]] = field(default_factory=dict)

    def record(self, day: str, estimated_kwh: float, measured_kwh: float) -> float:
        """Store a day and return measured / estimated as a percent rounded to 1 decimal.

        An estimate of 0 or less raises ValueError. Recording a day again replaces it.
        """
        if estimated_kwh <= 0:
            raise ValueError("estimate must be positive")
        self.days[day] = (estimated_kwh, measured_kwh)
        return round(100 * measured_kwh / estimated_kwh, 1)

    def underperforming(self) -> list[str]:
        """Return days, sorted, whose measured energy is more than tolerance_pct below the estimate.

        A day exactly tolerance_pct below is not reported.
        """
        flagged = []
        for day, (estimated, measured) in self.days.items():
            if measured < estimated * (1 - self.tolerance_pct / 100):
                flagged.append(day)
        return sorted(flagged)
