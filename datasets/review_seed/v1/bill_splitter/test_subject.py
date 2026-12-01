from decimal import Decimal

import pytest

from subject import Bill, allocate, parse_amount, percent_of, split_evenly


@pytest.fixture
def bill():
    b = Bill()
    b.add_diner("Cy")
    b.add_diner(" Ann ")
    b.add_diner("Bob")
    b.add_item("pizza", 3000)
    b.add_item("wine", 2001, ["ann", "BOB"])
    b.add_item("salad", 850, ["cy"])
    return b


def test_parse_amount_forms():
    assert parse_amount("12.5") == 1250
    assert parse_amount("$12.34") == 1234
    assert parse_amount(" 7 ") == 700
    assert parse_amount("0") == 0
    assert parse_amount("0.01") == 1


def test_parse_amount_errors():
    for bad in ("12.345", "-1", "abc", "$", "$-2"):
        with pytest.raises(ValueError):
            parse_amount(bad)


def test_allocate_largest_remainder():
    assert allocate(100, [1, 1, 1]) == [34, 33, 33]
    assert allocate(10, [3, 1]) == [8, 2]
    assert allocate(10, [1, 3]) == [3, 7]
    assert allocate(5, [2, 1, 1]) == [3, 1, 1]
    assert allocate(7, [0, 1]) == [0, 7]
    assert allocate(11, [1, 2, 3]) == [2, 4, 5]


def test_allocate_sums_to_total():
    parts = allocate(1463, [2001, 2000, 1850])
    assert parts == [500, 500, 463]
    assert sum(parts) == 1463


def test_allocate_errors():
    with pytest.raises(ValueError):
        allocate(10, [])
    with pytest.raises(ValueError):
        allocate(10, [0, 0])
    with pytest.raises(ValueError):
        allocate(10, [1, -1, 2])
    with pytest.raises(ValueError):
        allocate(-1, [1])
    assert allocate(0, [1, 2]) == [0, 0]


def test_split_evenly():
    assert split_evenly(100, 3) == [34, 33, 33]
    assert split_evenly(101, 3) == [34, 34, 33]
    assert split_evenly(5, 1) == [5]
    with pytest.raises(ValueError):
        split_evenly(100, 0)


def test_percent_of_half_up():
    assert percent_of(1000, "12.5") == 125
    assert percent_of(1005, "10") == 101
    assert percent_of(1004, "10") == 100
    assert percent_of(1000, Decimal("0")) == 0
    with pytest.raises(ValueError):
        percent_of(1000, "-1")


def test_add_diner_unique_ignoring_case():
    b = Bill()
    assert b.add_diner("  Ann ") == "Ann"
    with pytest.raises(ValueError):
        b.add_diner("ANN")
    with pytest.raises(ValueError):
        b.add_diner("   ")
    assert b.diners == ["Ann"]


def test_add_item_errors():
    b = Bill()
    with pytest.raises(ValueError):
        b.add_item("tea", 300)
    b.add_diner("Ann")
    with pytest.raises(ValueError):
        b.add_item("tea", 0)
    with pytest.raises(ValueError):
        b.add_item("tea", 300, [])
    with pytest.raises(KeyError):
        b.add_item("tea", 300, ["Zed"])
    b.add_item("tea", 1)
    assert b.items == [("tea", 1, ["Ann"])]


def test_diner_subtotals_sorted(bill):
    subtotals = bill.diner_subtotals()
    assert list(subtotals) == ["Ann", "Bob", "Cy"]
    assert subtotals == {"Ann": 2001, "Bob": 2000, "Cy": 1850}


def test_odd_cent_follows_sharer_order():
    b = Bill()
    for name in ("Cy", "Ann", "Bob"):
        b.add_diner(name)
    b.add_item("cake", 1000)
    assert b.diner_subtotals() == {"Ann": 333, "Bob": 333, "Cy": 334}
    b2 = Bill()
    for name in ("Cy", "Ann", "Bob"):
        b2.add_diner(name)
    b2.add_item("cake", 1000, ["Bob", "Ann", "Cy"])
    assert b2.diner_subtotals() == {"Ann": 333, "Bob": 334, "Cy": 333}


def test_subtotal_sort_ignores_case():
    b = Bill()
    b.add_diner("bea")
    b.add_diner("Al")
    b.add_item("x", 200)
    assert list(b.diner_subtotals()) == ["Al", "bea"]


def test_settle_with_tax_and_tip(bill):
    assert bill.settle("10", "15") == {"Ann": 2501, "Bob": 2500, "Cy": 2313}


def test_settle_total_matches(bill):
    paid = bill.settle("10", "15")
    assert sum(paid.values()) == 5851 + 585 + 878


def test_settle_without_extras(bill):
    assert bill.settle() == {"Ann": 2001, "Bob": 2000, "Cy": 1850}


def test_settle_tip_only_versus_tax_only():
    b = Bill()
    b.add_diner("A")
    b.add_diner("B")
    b.add_item("x", 3000, ["A"])
    b.add_item("y", 1000, ["B"])
    assert b.settle(tip_percent="20") == {"A": 3600, "B": 1200}
    assert b.settle(tax_percent="5", tip_percent="0") == {"A": 3150, "B": 1050}


def test_settle_diner_with_nothing_pays_zero(bill):
    bill.add_diner("Dan")
    paid = bill.settle("10", "15")
    assert paid["Dan"] == 0
    assert paid["Cy"] == 2313


def test_settle_empty_bill():
    b = Bill()
    assert b.settle("10", "10") == {}
    b.add_diner("Ann")
    assert b.settle("10", "10") == {"Ann": 0}


def test_bills_do_not_share_state():
    a = Bill()
    b = Bill()
    a.add_diner("Ann")
    a.add_item("x", 100)
    assert b.diners == []
    assert b.items == []
