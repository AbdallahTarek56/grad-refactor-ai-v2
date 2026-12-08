import pytest

from subject import (
    ExactChangeOnly,
    InsufficientFunds,
    SoldOut,
    VendingMachine,
    format_cents,
    make_change,
    total_value,
)


def test_format_cents():
    assert format_cents(105) == "$1.05"
    assert format_cents(0) == "$0.00"
    assert format_cents(12345) == "$123.45"
    assert format_cents(-50) == "-$0.50"


def test_total_value():
    assert total_value({25: 3, 100: 1}) == 175
    assert total_value({}) == 0
    with pytest.raises(ValueError):
        total_value({25: -1})


def test_make_change_greedy_mix():
    assert make_change(65, {25: 2, 10: 5, 5: 1}) == {25: 2, 10: 1, 5: 1}


def test_make_change_limited_stock():
    assert make_change(45, {25: 1, 10: 5}) == {25: 1, 10: 2}
    assert make_change(75, {25: 3}) == {25: 3}
    assert make_change(100, {25: 3}) is None


def test_make_change_greedy_can_fail():
    assert make_change(30, {25: 1, 10: 3}) is None


def test_make_change_zero_and_negative():
    assert make_change(0, {25: 1}) == {}
    with pytest.raises(ValueError):
        make_change(-5, {25: 1})


def test_make_change_leaves_inventory():
    inventory = {25: 2, 10: 1}
    make_change(35, inventory)
    assert inventory == {25: 2, 10: 1}


def _machine():
    machine = VendingMachine({25: 4, 10: 4, 5: 4})
    machine.load("a1", "Cola", 125, 2)
    return machine


def test_exact_payment():
    machine = _machine()
    machine.insert(100)
    assert machine.insert(25) == 125
    assert machine.select("A1") == ("Cola", {})
    assert machine.slots["A1"].stock == 1
    assert machine.balance == 0
    assert machine.sales == ["Cola"]
    assert machine.coins[100] == 1
    assert machine.coins[25] == 5


def test_change_paid_from_box():
    machine = _machine()
    machine.insert(200)
    assert machine.select(" a1 ") == ("Cola", {25: 3})
    assert machine.coins[25] == 1
    assert machine.coins[200] == 1


def test_insufficient_funds_keeps_state():
    machine = _machine()
    machine.insert(100)
    with pytest.raises(InsufficientFunds):
        machine.select("A1")
    assert machine.balance == 100
    assert machine.slots["A1"].stock == 2


def test_one_cent_short():
    machine = VendingMachine({5: 10})
    machine.load("B2", "Gum", 30, 1)
    machine.insert(25)
    with pytest.raises(InsufficientFunds):
        machine.select("B2")
    machine.insert(5)
    assert machine.select("B2") == ("Gum", {})


def test_sold_out():
    machine = VendingMachine()
    machine.load("C3", "Chips", 100, 0)
    machine.insert(100)
    with pytest.raises(SoldOut):
        machine.select("C3")
    assert machine.balance == 100


def test_exact_change_only():
    machine = VendingMachine()
    machine.load("A1", "Cola", 125, 1)
    machine.insert(200)
    with pytest.raises(ExactChangeOnly):
        machine.select("A1")
    assert machine.balance == 200
    assert machine.slots["A1"].stock == 1
    assert machine.sales == []


def test_unknown_slot():
    with pytest.raises(KeyError):
        _machine().select("Z9")


def test_insert_and_constructor_reject_bad_coins():
    machine = VendingMachine()
    with pytest.raises(ValueError):
        machine.insert(1)
    assert machine.balance == 0
    with pytest.raises(ValueError):
        VendingMachine({50: 1})


def test_refund():
    machine = VendingMachine()
    machine.insert(100)
    machine.insert(25)
    assert machine.refund() == {100: 1, 25: 1}
    assert machine.balance == 0
    assert machine.coins[100] == 0
    assert machine.refund() == {}


def test_load_existing_slot_adds_stock():
    machine = _machine()
    machine.load("A1", "Cola Zero", 150, 3)
    assert machine.slots["A1"].stock == 5
    assert machine.slots["A1"].price == 150
    assert machine.slots["A1"].name == "Cola Zero"


def test_load_validation():
    machine = VendingMachine()
    with pytest.raises(ValueError):
        machine.load("A1", "x", 0, 1)
    with pytest.raises(ValueError):
        machine.load("A1", "x", 10, -1)
    machine.load("A1", "x", 1, 0)
    assert machine.slots["A1"].stock == 0


def test_revenue():
    machine = _machine()
    for _ in range(2):
        machine.insert(100)
        machine.insert(25)
        machine.select("A1")
    assert machine.revenue() == 250
    assert machine.revenue({"Cola": 100}) == 200


def test_machines_do_not_share_coins():
    first = VendingMachine()
    second = VendingMachine()
    first.insert(25)
    assert second.coins[25] == 0
    assert second.balance == 0
