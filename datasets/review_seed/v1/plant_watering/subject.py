"""Houseplant watering reminders with seasonal intervals, pot size and snoozing."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

BASE_INTERVAL_DAYS = {"succulent": 14, "fern": 3, "pothos": 7, "ficus": 6, "cactus": 21, "seedling": 1}
SEASON_FACTOR = {"winter": 1.5, "spring": 1.0, "summer": 0.75, "autumn": 1.0}
LARGE_POT_LITERS = 10.0
SMALL_POT_LITERS = 1.0
MAX_SNOOZE_DAYS = 7


def season_of(day: date) -> str:
    """Return the northern-hemisphere season by month: Dec-Feb winter, Mar-May spring, Jun-Aug summer, Sep-Nov autumn."""
    month = day.month
    if month in (12, 1, 2):
        return "winter"
    if month <= 5:
        return "spring"
    if month <= 8:
        return "summer"
    return "autumn"


def watering_interval(species: str, on: date, pot_liters: float = 2.0) -> int:
    """Return days between waterings for a species on a given date.

    base days * season factor, rounded half up to whole days; then one day more
    for pots of 10 liters or more and one day less for pots under 1 liter. Never
    below 1. Species is case-insensitive; unknown species raise ValueError.
    """
    key = species.strip().lower()
    if key not in BASE_INTERVAL_DAYS:
        raise ValueError(f"unknown species: {species!r}")
    days = math.floor(BASE_INTERVAL_DAYS[key] * SEASON_FACTOR[season_of(on)] + 0.5)
    if pot_liters >= LARGE_POT_LITERS:
        days += 1
    elif pot_liters < SMALL_POT_LITERS:
        days -= 1
    return max(1, days)


@dataclass
class Plant:
    name: str
    species: str
    pot_liters: float = 2.0
    last_watered: date | None = None
    snoozed_until: date | None = None


class PlantCare:
    """Keeps plants by case-insensitive name and works out who needs water."""

    def __init__(self) -> None:
        self.plants: dict[str, Plant] = {}

    def add(self, plant: Plant) -> None:
        """Add a plant; the species is checked and a name already used (any case) raises ValueError."""
        key = plant.name.lower()
        if key in self.plants:
            raise ValueError(f"plant {plant.name!r} already exists")
        watering_interval(plant.species, date(2000, 1, 1))
        self.plants[key] = plant

    def get(self, name: str) -> Plant:
        """Return a plant by name, case-insensitive; KeyError if unknown."""
        return self.plants[name.lower()]

    def water(self, name: str, on: date) -> date:
        """Record watering on `on`, clear any snooze, and return the next due date.

        Watering before the last recorded watering raises ValueError.
        """
        plant = self.get(name)
        if plant.last_watered is not None and on < plant.last_watered:
            raise ValueError("cannot water before the last watering")
        plant.last_watered = on
        plant.snoozed_until = None
        return self.next_due(name)

    def next_due(self, name: str) -> date | None:
        """Return last watering + interval (season taken at the last watering), or None if never watered."""
        plant = self.get(name)
        if plant.last_watered is None:
            return None
        interval = watering_interval(plant.species, plant.last_watered, plant.pot_liters)
        return plant.last_watered + timedelta(days=interval)

    def overdue_days(self, name: str, today: date) -> int:
        """Return how many days past the due date `today` is (0 when not yet due or due today, 0 if never watered)."""
        due = self.next_due(name)
        if due is None:
            return 0
        return max(0, (today - due).days)

    def snooze(self, name: str, today: date, days: int = 1) -> date:
        """Hide a plant's reminder until today + days and return that date; days must be 1..7 inclusive."""
        if not 1 <= days <= MAX_SNOOZE_DAYS:
            raise ValueError("snooze must be 1 to 7 days")
        plant = self.get(name)
        plant.snoozed_until = today + timedelta(days=days)
        return plant.snoozed_until

    def due_today(self, today: date) -> list[str]:
        """Return names of plants that need water today, most overdue first, then by name.

        A plant is due when it was never watered or its due date is on or before
        today. It is skipped while snoozed, which lasts while today is before
        snoozed_until (on that date it shows again). Never-watered plants sort as
        most overdue.
        """
        due = []
        for plant in self.plants.values():
            if plant.snoozed_until is not None and today < plant.snoozed_until:
                continue
            next_date = self.next_due(plant.name)
            if next_date is None:
                due.append((math.inf, plant.name))
            elif next_date <= today:
                due.append((self.overdue_days(plant.name, today), plant.name))
        due.sort(key=lambda item: (-item[0], item[1]))
        return [name for _, name in due]
