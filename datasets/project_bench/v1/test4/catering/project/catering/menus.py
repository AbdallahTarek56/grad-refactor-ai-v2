"""Dishes and the menus offered to clients."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

COURSES = ("starter", "main", "dessert")
DIETS = ("vegetarian", "vegan", "gluten-free", "halal")


@dataclass(frozen=True)
class Dish:
    """One dish, its price per guest and who can eat it."""

    name: str
    course: str
    price_per_head: Decimal
    suitable_for: frozenset[str] = frozenset()
    allergens: frozenset[str] = frozenset()


@dataclass
class Menu:
    """A set menu. Clients pay for at least ``minimum_guests`` guests."""

    name: str
    dishes: list[Dish] = field(default_factory=list)
    minimum_guests: int = 20

    def price_per_head(self) -> Decimal:
        """Price per guest: one portion of the first dish of each course."""
        return sum(
            (dishes[0].price_per_head for dishes in self.courses().values()),
            Decimal("0"),
        )

    def courses(self) -> dict[str, list[Dish]]:
        """The dishes grouped by course, in serving order, skipping empty courses."""
        grouped: dict[str, list[Dish]] = {course: [] for course in COURSES}
        for dish in self.dishes:
            if dish.course not in grouped:
                raise ValueError(f"{dish.name} has unknown course {dish.course!r}")
            grouped[dish.course].append(dish)
        return {course: dishes for course, dishes in grouped.items() if dishes}


def suits(dish: Dish, diet: str) -> bool:
    """True when a guest with ``diet`` can eat the dish. Vegan dishes are vegetarian too."""
    if diet in dish.suitable_for:
        return True
    return diet == "vegetarian" and "vegan" in dish.suitable_for


def first_suitable(dishes: list[Dish], diet: str) -> Dish | None:
    """The first of ``dishes`` a guest with ``diet`` can eat, or None."""
    return next((dish for dish in dishes if suits(dish, diet)), None)


def free_of(menu: Menu, allergens: set[str]) -> list[Dish]:
    """Dishes containing none of the allergens; names are compared case-insensitively."""
    unwanted = {allergen.lower() for allergen in allergens}
    return [
        dish
        for dish in menu.dishes
        if not {allergen.lower() for allergen in dish.allergens} & unwanted
    ]


def _price_with_markup(menu: Menu, markup: Decimal) -> Decimal:
    """Price per head with a kitchen markup added, to whole pence."""
    return (menu.price_per_head() * (1 + markup)).quantize(Decimal("0.01"))
