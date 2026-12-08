from decimal import Decimal

import pytest

from catering.purchasing import (
    CatalogueItem,
    Ingredient,
    Recipe,
    order_text,
    packs_to_buy,
    purchase_order,
    requirements,
    scale,
)

SOUP = Recipe("Pea soup", 10, (Ingredient("peas", 1000.0), Ingredient("stock", 2000.0)))


def test_scale_adds_the_overage():
    scaled = scale(SOUP, 20)
    assert scaled["peas"] == pytest.approx(2100.0)
    assert scaled["stock"] == pytest.approx(4200.0)


def test_requirements_add_up_over_events(make_event):
    recipes = {
        "Pea soup": SOUP,
        "Lamb rump": Recipe("Lamb rump", 1, (Ingredient("lamb", 180.0),)),
        "Lemon tart": Recipe("Lemon tart", 8, (Ingredient("lemons", 4.0),)),
    }
    totals = requirements([make_event(20), make_event(30)], recipes)
    assert totals["peas"] == pytest.approx(5250.0)
    assert totals["lamb"] == pytest.approx(9450.0)


def test_exact_packs():
    assert packs_to_buy(3000.0, 1000.0) == 3


def test_nothing_to_buy_when_stock_covers_it():
    assert packs_to_buy(500.0, 1000.0, on_hand=600.0) == 0


def test_purchase_order_and_text():
    catalogue = {
        "flour": CatalogueItem("flour", 1000.0, Decimal("1.80")),
        "cream": CatalogueItem("cream", 1000.0, Decimal("4.20")),
    }
    lines = purchase_order({"flour": 3000.0, "cream": 500.0}, catalogue, {"cream": 600.0})
    assert [(line.ingredient, line.packs, line.cost) for line in lines] == [
        ("flour", 3, Decimal("5.40")),
    ]
    text = order_text(lines)
    assert text.splitlines()[2].split() == ["flour", "3", "5.40"]
    assert text.splitlines()[-1].split() == ["Total", "5.40"]
