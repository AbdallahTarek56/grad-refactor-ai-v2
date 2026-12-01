import sqlite3
from datetime import date, time
from decimal import Decimal

import pytest

from catering.clients import ClientBook
from catering.events import Event
from catering.menus import Dish, Menu
from catering.purchasing import CatalogueItem, packs_to_buy, purchase_order
from catering.quotes import food_line, staff_line
from catering.staffing import Shift, build_rota, shift_hours


def make_menu() -> Menu:
    return Menu(
        "Coast",
        [
            Dish("Crab cake", "starter", Decimal("9.00")),
            Dish("Hake", "main", Decimal("21.00"), frozenset({"gluten-free"})),
            Dish("Posset", "dessert", Decimal("7.00"), frozenset({"vegetarian"})),
        ],
        minimum_guests=30,
    )


def make_event(guests: int, start: time = time(18, 0), end: time = time(22, 0)) -> Event:
    return Event("E9", "Quay Sailing Club", date(2026, 7, 4), start, end, guests, make_menu())


def test_B1_shift_ending_after_midnight_has_positive_length():
    assert shift_hours(time(17, 0), time(1, 30)) == 8.5
    assert Shift("Ana", "server", date(2026, 7, 4), time(22, 0), time(2, 0)).hours == 4.0


def test_B1_late_event_staff_cost_counts_hours_past_midnight():
    line = staff_line(make_event(40, time(19, 0), time(23, 30)))
    assert line.amount == Decimal("442.50")


def test_B2_exactly_one_hundred_guests_get_the_large_event_discount():
    assert food_line(make_event(100)).amount == Decimal("3404.00")


def test_B3_part_packs_are_rounded_up():
    assert packs_to_buy(2300.0, 1000.0) == 3
    assert packs_to_buy(2400.0, 1000.0, on_hand=200.0) == 3
    assert packs_to_buy(100.0, 1000.0) == 1


def test_B3_order_covers_what_is_needed():
    catalogue = {"butter": CatalogueItem("butter", 250.0, Decimal("2.10"))}
    lines = purchase_order({"butter": 1300.0}, catalogue, {})
    assert lines[0].packs == 6
    assert lines[0].cost == Decimal("12.60")


@pytest.fixture
def book():
    clients = ClientBook(sqlite3.connect(":memory:"))
    clients.add("O'Brien Weddings", "hello@obrien.example")
    clients.add("Quay Sailing Club", "social@quay.example")
    return clients


def test_S1_name_search_treats_input_as_data(book):
    assert [c.name for c in book.find_by_name("O'Brien")] == ["O'Brien Weddings"]
    assert book.find_by_name("%' OR 1=1 --") == []


def test_keep_name_search_finds_partial_matches(book):
    assert [c.name for c in book.find_by_name("Club")] == ["Quay Sailing Club"]
    assert len(book.find_by_name("i")) == 2


def test_keep_update_stores_values_with_quotes(book):
    client_id = book.find_by_name("Quay")[0].client_id
    book.update(client_id, name="Quay's Sailing Club", email="x@quay.example")
    client = book.get(client_id)
    assert client.name == "Quay's Sailing Club"
    assert client.email == "x@quay.example"


def test_keep_update_refuses_columns_outside_the_list(book):
    client_id = book.find_by_name("Quay")[0].client_id
    with pytest.raises(ValueError):
        book.update(client_id, **{"name = 'x', email": "y"})
    assert book.get(client_id).name == "Quay Sailing Club"


def test_keep_same_seed_gives_same_rota():
    servers = [f"S{i}" for i in range(10)]
    chefs = ["C1", "C2", "C3"]
    first = build_rota(make_event(60), servers, chefs, seed=11)
    second = build_rota(make_event(60), servers, chefs, seed=11)
    assert first == second
    assert len({shift.staff for shift in first}) == len(first) == 5


def test_keep_daytime_shift_and_small_event_prices():
    assert shift_hours(time(9, 15), time(17, 45)) == 8.5
    assert food_line(make_event(99)).amount == Decimal("3663.00")
    assert food_line(make_event(10)).amount == Decimal("1110.00")


def test_keep_whole_packs_and_stock():
    assert packs_to_buy(2000.0, 500.0) == 4
    assert packs_to_buy(900.0, 500.0, on_hand=1000.0) == 0
