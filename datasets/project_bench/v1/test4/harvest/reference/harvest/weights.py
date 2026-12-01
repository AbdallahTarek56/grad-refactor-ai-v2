"""Turning shed-scale readings into saleable weights."""

from __future__ import annotations

from collections.abc import Iterable

from harvest.models import HarvestEntry

#: Moisture (percent) at which each grain is bought at its full weight.
STANDARD_MOISTURE = {"wheat": 14.0, "barley": 14.5, "maize": 15.5}


def tare_kg(crates: int) -> float:
    """Empty weight of a number of standard harvest crates."""
    if crates < 0:
        raise ValueError("crate count cannot be negative")
    return round(crates * 1.8, 2)


def net_kg(entry: HarvestEntry) -> float:
    """Shed-scale weight less the empty crates, never below zero."""
    return max(round(entry.gross_kg - entry.crates * 1.8, 2), 0.0)


def moisture_adjusted_kg(crop: str, net: float, moisture_pct: float) -> float:
    """Grain weight corrected to the crop's standard moisture.

    The dry matter in the load is kept and re-expressed at the standard
    moisture, so grain wetter than the standard is paid on less weight and
    drier grain on more. Crops without a standard are returned unchanged.
    """
    standard = STANDARD_MOISTURE.get(crop)
    if standard is None:
        return net
    if not 0 <= moisture_pct < 100:
        raise ValueError(f"moisture out of range: {moisture_pct}")
    return round(net * (100 - moisture_pct) / (100 - standard), 2)


def saleable_kg(entry: HarvestEntry) -> float:
    """Net weight of a load, moisture-corrected when it is grain."""
    net = net_kg(entry)
    if entry.moisture_pct is None:
        return net
    return moisture_adjusted_kg(entry.crop, net, entry.moisture_pct)


def total_saleable(entries: Iterable[HarvestEntry]) -> float:
    """Saleable kilograms over many loads."""
    return round(sum(saleable_kg(entry) for entry in entries), 2)
