from decimal import Decimal

import pytest

from catering.events import portions_by_dish, standard_guests, unmet_diets
from catering.menus import Dish, Menu, free_of, suits


def test_price_per_head_takes_the_first_dish_of_each_course(menu):
    assert menu.price_per_head() == Decimal("37.00")


def test_vegan_dish_suits_vegetarians():
    soup = Dish("Soup", "starter", Decimal("5"), frozenset({"vegan"}))
    assert suits(soup, "vegetarian")
    assert not suits(soup, "halal")


def test_free_of_ignores_case(menu):
    names = [dish.name for dish in free_of(menu, {"gluten", "MILK"})]
    assert names == ["Pea soup", "Lamb rump", "Sorbet"]


def test_unknown_course_is_rejected():
    with pytest.raises(ValueError):
        Menu("Odd", [Dish("Bread", "side", Decimal("2"))]).courses()


def test_standard_guests(make_event):
    assert standard_guests(make_event(60, {"vegetarian": 6, "gluten-free": 3})) == 51


def test_too_many_dietary_guests_is_rejected(make_event):
    with pytest.raises(ValueError):
        make_event(5, {"vegetarian": 6})


def test_unmet_diets(make_event):
    assert unmet_diets(make_event(60, {"vegan": 2, "halal": 4})) == ["vegan"]


def test_portions_by_dish(make_event):
    portions = portions_by_dish(make_event(60, {"vegetarian": 6, "gluten-free": 3}))
    assert portions == {
        "Pea soup": 60,
        "Lamb rump": 54,
        "Squash risotto": 6,
        "Lemon tart": 57,
        "Sorbet": 3,
    }
