"""Client events: when they run, how many guests come and what they can eat."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time

from catering.menus import DIETS, Menu, first_suitable


@dataclass
class Event:
    """A booked event.

    ``dietary`` maps a diet to the number of guests who need it; every other
    guest eats the standard menu.
    """

    event_id: str
    client: str
    day: date
    start: time
    end: time
    guest_count: int
    menu: Menu
    dietary: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.guest_count <= 0:
            raise ValueError("an event needs at least one guest")
        for diet, guests in self.dietary.items():
            if diet not in DIETS:
                raise ValueError(f"unknown diet {diet!r}")
            if guests < 0:
                raise ValueError(f"negative guest count for {diet}")
        if sum(self.dietary.values()) > self.guest_count:
            raise ValueError("more dietary guests than guests")


def standard_guests(event: Event) -> int:
    """Guests without a dietary need."""
    return event.guest_count - sum(event.dietary.values())


def unmet_diets(event: Event) -> list[str]:
    """Diets of the event's guests for which the menu has no main course."""
    mains = event.menu.courses().get("main", [])
    return sorted(
        diet
        for diet, guests in event.dietary.items()
        if guests and first_suitable(mains, diet) is None
    )


def portions_by_dish(event: Event) -> dict[str, int]:
    """Portions of each dish the kitchen has to prepare.

    Standard guests get the first dish of every course; a guest with a
    dietary need gets, for every course, the first dish suitable for them.
    """
    groups = {"": standard_guests(event), **event.dietary}
    portions: dict[str, int] = {}
    for diet, guests in groups.items():
        if not guests:
            continue
        for course, dishes in event.menu.courses().items():
            dish = first_suitable(dishes, diet) if diet else dishes[0]
            if dish is None:
                raise ValueError(f"no {course} on {event.menu.name} for {diet} guests")
            portions[dish.name] = portions.get(dish.name, 0) + guests
    return portions
