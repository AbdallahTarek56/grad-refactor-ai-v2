from decimal import Decimal

import pytest

from subject import (
    PriceList,
    charm_round,
    margin_to_markup,
    markup_for_cost,
    markup_to_margin,
    price_from_margin,
)


def D(text):
    return Decimal(text)


@pytest.fixture
def pl():
    p = PriceList()
    p.add_item(" a1 ", D("8.00"), "Snacks")
    p.add_item("B2", D("40.00"), "drinks")
    p.add_item("C3", D("150.00"), "tools")
    p.add_item("D4", D("300.00"), " TOOLS ")
    return p


def test_markup_to_margin():
    assert markup_to_margin(D("25")) == D("20.00")
    assert markup_to_margin(D("100")) == D("50.00")
    assert markup_to_margin(D("60")) == D("37.50")
    assert markup_to_margin(D("40")) == D("28.57")
    assert markup_to_margin(D("0")) == D("0.00")
    with pytest.raises(ValueError):
        markup_to_margin(D("-100"))


def test_margin_to_markup():
    assert margin_to_markup(D("20")) == D("25.00")
    assert margin_to_markup(D("50")) == D("100.00")
    assert margin_to_markup(D("30")) == D("42.86")
    assert margin_to_markup(D("99")) == D("9900.00")
    with pytest.raises(ValueError):
        margin_to_markup(D("100"))


def test_price_from_margin():
    assert price_from_margin(D("60"), D("40")) == D("100.00")
    assert price_from_margin(D("10"), D("33")) == D("14.93")
    assert price_from_margin(D("10"), D("0")) == D("10.00")
    with pytest.raises(ValueError):
        price_from_margin(D("10"), D("100"))


def test_charm_round():
    assert charm_round(D("12.30")) == D("12.99")
    assert charm_round(D("12.99")) == D("12.99")
    assert charm_round(D("13.00")) == D("13.99")
    assert charm_round(D("1.00")) == D("1.99")
    assert charm_round(D("0.50")) == D("0.50")
    assert charm_round(D("0.99")) == D("0.99")


def test_markup_bands_inclusive():
    assert markup_for_cost(D("10")) == D("100")
    assert markup_for_cost(D("10.01")) == D("60")
    assert markup_for_cost(D("50")) == D("60")
    assert markup_for_cost(D("50.01")) == D("40")
    assert markup_for_cost(D("200")) == D("40")
    assert markup_for_cost(D("200.01")) == D("25")
    assert markup_for_cost(D("0.01")) == D("100")


def test_markup_for_cost_rejects_non_positive():
    with pytest.raises(ValueError):
        markup_for_cost(D("0"))


def test_add_item_normalizes_and_validates(pl):
    assert pl.items["A1"] == (D("8.00"), "snacks")
    assert pl.items["D4"] == (D("300.00"), "tools")
    with pytest.raises(ValueError):
        pl.add_item("a1", D("1"), "x")
    with pytest.raises(ValueError):
        pl.add_item("E5", D("0"), "x")
    assert len(pl.items) == 4


def test_prices_from_bands(pl):
    assert pl.price("A1", charm=False) == D("16.00")
    assert pl.price("a1") == D("16.99")
    assert pl.price("B2") == D("64.99")
    assert pl.price("C3", charm=False) == D("210.00")
    assert pl.price("D4") == D("375.99")


def test_price_rounds_half_up():
    p = PriceList()
    p.add_item("X", D("10.005"), "misc")
    assert p.price("X", charm=False) == D("16.01")


def test_category_override(pl):
    pl.set_category_markup(" Tools ", D("50"))
    assert pl.markup_of("C3") == D("50")
    assert pl.price("C3", charm=False) == D("225.00")
    assert pl.price("D4", charm=False) == D("450.00")
    assert pl.markup_of("B2") == D("60")


def test_unknown_sku(pl):
    with pytest.raises(KeyError):
        pl.price("ZZ")


def test_margin_of(pl):
    assert pl.margin_of("A1") == D("52.91")
    assert pl.margin_of("B2") == D("38.45")
    assert pl.margin_of("C3") == D("28.91")
    assert pl.margin_of("D4") == D("20.21")


def test_below_margin_strict(pl):
    assert pl.below_margin(D("30")) == ["C3", "D4"]
    assert pl.below_margin(D("28.91")) == ["D4"]
    assert pl.below_margin(D("28.92")) == ["C3", "D4"]
    assert pl.below_margin(D("0")) == []


def test_apply_cost_increase_category(pl):
    assert pl.apply_cost_increase(D("10"), "TOOLS") == 2
    assert pl.items["C3"][0] == D("165.00")
    assert pl.items["D4"][0] == D("330.00")
    assert pl.items["A1"][0] == D("8.00")


def test_apply_cost_increase_all_and_rounding():
    p = PriceList()
    p.add_item("A", D("0.30"), "x")
    p.add_item("B", D("40"), "y")
    assert p.apply_cost_increase(D("2.5")) == 2
    assert p.items["A"][0] == D("0.31")
    assert p.items["B"][0] == D("41.00")


def test_apply_cost_increase_errors_and_unknown_category(pl):
    with pytest.raises(ValueError):
        pl.apply_cost_increase(D("-100"))
    assert pl.apply_cost_increase(D("5"), "garden") == 0
    assert pl.apply_cost_increase(D("-50"), "snacks") == 1
    assert pl.items["A1"][0] == D("4.00")


def test_price_lists_do_not_share_state():
    a = PriceList()
    b = PriceList()
    a.add_item("X", D("1"), "misc")
    a.set_category_markup("misc", D("10"))
    assert b.items == {}
    assert b.category_markup == {}


def test_zero_override_only_for_its_category(pl):
    pl.set_category_markup("snacks", D("0"))
    assert pl.price("A1", charm=False) == D("8.00")
    assert pl.price("A1") == D("8.99")
    assert pl.markup_of("C3") == D("40")
    assert pl.margin_of("A1") == D("11.01")
