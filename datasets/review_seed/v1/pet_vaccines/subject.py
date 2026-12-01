"""Pet vaccination due dates from first-dose age and booster intervals."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

# species -> vaccine -> (age in weeks for the first dose, booster interval in months)
SCHEDULES = {
    "dog": {"rabies": (12, 36), "dhpp": (8, 12), "leptospirosis": (12, 12)},
    "cat": {"rabies": (12, 12), "fvrcp": (8, 36)},
}


def add_months(day: date, months: int) -> date:
    """Return the same day `months` later, clamped to the month's last day (Jan 31 + 1 month = Feb 28 or 29).

    Negative months go back in time.
    """
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))


def age_in_weeks(birth: date, today: date) -> int:
    """Return completed weeks of age (whole days // 7); ValueError when today is before birth."""
    if today < birth:
        raise ValueError("today is before birth")
    return (today - birth).days // 7


@dataclass
class Pet:
    name: str
    species: str
    birth: date
    doses: dict[str, list[date]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.species = self.species.strip().lower()
        if self.species not in SCHEDULES:
            raise ValueError(f"no schedule for species {self.species!r}")

    def _vaccine(self, vaccine: str) -> str:
        key = vaccine.strip().lower()
        if key not in SCHEDULES[self.species]:
            raise ValueError(f"{key!r} is not on the {self.species} schedule")
        return key

    def record_dose(self, vaccine: str, given_on: date) -> int:
        """Record a dose and return how many doses of that vaccine the pet has had.

        The vaccine name is case-insensitive and must be on the species schedule.
        A dose before the birth date or a second dose on the same date raises
        ValueError. Doses are kept in date order.
        """
        key = self._vaccine(vaccine)
        if given_on < self.birth:
            raise ValueError("dose given before birth")
        doses = self.doses.setdefault(key, [])
        if given_on in doses:
            raise ValueError("dose already recorded on that date")
        doses.append(given_on)
        doses.sort()
        return len(doses)

    def due_date(self, vaccine: str) -> date:
        """Return when the next dose is due.

        Without doses it is birth + first-dose age in weeks; otherwise it is the
        latest dose plus the booster interval in months (see add_months).
        """
        key = self._vaccine(vaccine)
        first_weeks, interval_months = SCHEDULES[self.species][key]
        doses = self.doses.get(key)
        if not doses:
            return self.birth + timedelta(weeks=first_weeks)
        return add_months(doses[-1], interval_months)

    def status(self, vaccine: str, today: date, soon_days: int = 30) -> str:
        """Return "overdue" when today is after the due date, "due soon" when the due date is
        today or within the next soon_days days (inclusive), otherwise "ok"."""
        due = self.due_date(vaccine)
        if today > due:
            return "overdue"
        if (due - today).days <= soon_days:
            return "due soon"
        return "ok"


class Household:
    """Pets kept together, for combined reminders."""

    def __init__(self) -> None:
        self.pets: dict[str, Pet] = {}

    def add(self, pet: Pet) -> None:
        """Add a pet; a name already used (case-insensitive) raises ValueError."""
        key = pet.name.lower()
        if key in self.pets:
            raise ValueError(f"pet {pet.name!r} already added")
        self.pets[key] = pet

    def reminders(self, today: date, within_days: int = 30) -> list[tuple[date, str, str]]:
        """Return (due date, pet name, vaccine) for every dose due on or before today + within_days.

        Overdue doses are included. Sorted by due date, then pet name, then vaccine.
        """
        limit = today + timedelta(days=within_days)
        found = []
        for pet in self.pets.values():
            for vaccine in SCHEDULES[pet.species]:
                due = pet.due_date(vaccine)
                if due <= limit:
                    found.append((due, pet.name, vaccine))
        return sorted(found)

    def overdue_count(self, today: date) -> int:
        """Return how many vaccines, across all pets, are overdue on `today`."""
        return sum(
            1
            for pet in self.pets.values()
            for vaccine in SCHEDULES[pet.species]
            if pet.status(vaccine, today) == "overdue"
        )
