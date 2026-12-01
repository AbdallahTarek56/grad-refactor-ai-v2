from datetime import date, time
from decimal import Decimal

import pytest

from catering.events import Event
from catering.menus import Dish, Menu


@pytest.fixture
def menu() -> Menu:
    return Menu(
        "Garden",
        [
            Dish("Pea soup", "starter", Decimal("8.50"), frozenset({"vegan", "gluten-free"})),
            Dish("Lamb rump", "main", Decimal("22.00"), frozenset({"gluten-free", "halal"})),
            Dish("Squash risotto", "main", Decimal("18.00"), frozenset({"vegetarian"}), frozenset({"Milk"})),
            Dish("Lemon tart", "dessert", Decimal("6.50"), frozenset({"vegetarian"}), frozenset({"Gluten", "Egg"})),
            Dish("Sorbet", "dessert", Decimal("5.00"), frozenset({"vegan", "gluten-free"})),
        ],
        minimum_guests=20,
    )


@pytest.fixture
def make_event(menu):
    def make(
        guests: int = 60,
        dietary: dict[str, int] | None = None,
        start: time = time(18, 0),
        end: time = time(22, 0),
    ) -> Event:
        return Event("E1", "Harbour Rowing Club", date(2026, 6, 13), start, end, guests, menu, dietary or {})

    return make
