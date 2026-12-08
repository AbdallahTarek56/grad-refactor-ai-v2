import sqlite3
from decimal import Decimal

import pytest

from catering.clients import ClientBook
from catering.quotes import build_quote, deposit, food_line, quote_text, staff_line


def test_food_line_charges_the_minimum(make_event):
    assert food_line(make_event(12)).amount == Decimal("740.00")


def test_large_event_discount(make_event):
    assert food_line(make_event(150)).amount == Decimal("5106.00")


def test_staff_line(make_event):
    assert staff_line(make_event(60)).amount == Decimal("703.50")


def test_quote_total_and_deposit(make_event):
    quote = build_quote(make_event(60))
    assert quote.total == Decimal("3215.85")
    assert deposit(quote) == Decimal("964.76")
    assert quote_text(quote).splitlines()[-1].split() == ["Total", "3215.85"]


@pytest.fixture
def book():
    return ClientBook(sqlite3.connect(":memory:"))


def test_add_and_get(book):
    client_id = book.add("Harbour Rowing Club", "events@hrc.example")
    assert book.get(client_id).email == "events@hrc.example"
    assert book.get(client_id + 1) is None


def test_find_by_name(book):
    book.add("Harbour Rowing Club", "events@hrc.example")
    book.add("Hillside School", "office@hillside.example")
    assert [c.name for c in book.find_by_name("Harbour")] == ["Harbour Rowing Club"]


def test_update(book):
    client_id = book.add("Harbour Rowing Club", "events@hrc.example")
    book.update(client_id, phone="01632 960123")
    assert book.get(client_id).phone == "01632 960123"


def test_update_rejects_unknown_fields(book):
    client_id = book.add("Harbour Rowing Club", "events@hrc.example")
    with pytest.raises(ValueError):
        book.update(client_id, notes="regular")
