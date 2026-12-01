"""Season summaries for the farm office."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date

from harvest.models import Field, HarvestEntry, Lot
from harvest.weights import saleable_kg


def field_summary(entries: Iterable[HarvestEntry]) -> dict[str, dict[str, float]]:
    """Loads, crates and saleable kilograms for each field."""
    summary: dict[str, dict[str, float]] = {}
    for entry in entries:
        row = summary.setdefault(entry.field_id, {"loads": 0, "crates": 0, "kg": 0.0})
        row["loads"] += 1
        row["crates"] += entry.crates
        row["kg"] = round(row["kg"] + saleable_kg(entry), 2)
    return summary


def crop_summary(entries: Iterable[HarvestEntry]) -> dict[str, dict[str, float]]:
    """Loads, crates and saleable kilograms for each crop."""
    summary: dict[str, dict[str, float]] = {}
    for entry in entries:
        row = summary.setdefault(entry.crop, {"loads": 0, "crates": 0, "kg": 0.0})
        row["loads"] += 1
        row["crates"] += entry.crates
        row["kg"] = round(row["kg"] + saleable_kg(entry), 2)
    return summary


def yield_per_hectare(
    entries: Iterable[HarvestEntry], fields: Mapping[str, Field]
) -> dict[str, float]:
    """Saleable kilograms per hectare for each field, to one decimal."""
    totals = field_summary(entries)
    return {
        field_id: round(row["kg"] / fields[field_id].area_ha, 1)
        for field_id, row in totals.items()
    }


def daily_log(entries: Iterable[HarvestEntry], day: date) -> list[str]:
    """One line per load picked on a day, in the order they were weighed."""
    return [
        f"{entry.entry_id} {entry.field_id} {entry.crop} {entry.crates} crates "
        f"{saleable_kg(entry):.2f} kg"
        for entry in entries
        if entry.picked_on == day
    ]


def stock_report(lots: Iterable[Lot], today: date) -> list[str]:
    """Lots still in store, oldest first, with their age in days."""
    in_store = sorted((lot for lot in lots if lot.remaining_kg > 0), key=lambda lot: lot.harvested)
    return [
        f"{lot.lot_id} {lot.crop} {lot.grade} {lot.remaining_kg:.1f} kg "
        f"({(today - lot.harvested).days} d)"
        for lot in in_store
    ]
