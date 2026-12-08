from decimal import Decimal

import pytest

from harvest.pricing import PriceList, apply_discount, line_total


def sample_prices() -> PriceList:
    prices = PriceList.in_memory()
    prices.set_price("tomato", "extra", Decimal("2.40"))
    prices.set_price("tomato", "I", Decimal("1.90"))
    prices.set_price("apple", "I", Decimal("1.30"))
    return prices


def test_price_lookup_and_replace():
    prices = sample_prices()
    assert prices.price("tomato", "I") == Decimal("1.90")
    prices.set_price("tomato", "I", Decimal("2.05"))
    assert prices.price("tomato", "I") == Decimal("2.05")


def test_missing_price():
    with pytest.raises(KeyError):
        sample_prices().price("pepper", "II")


def test_prices_for_crop():
    assert sample_prices().prices_for_crop("tomato") == {
        "I": Decimal("1.90"),
        "extra": Decimal("2.40"),
    }
    assert sample_prices().prices_for_crop("pepper") == {}


def test_price_board():
    board = sample_prices().price_board(["tomato", "apple"])
    assert board == [
        ("apple", "I", Decimal("1.30")),
        ("tomato", "I", Decimal("1.90")),
        ("tomato", "extra", Decimal("2.40")),
    ]
    assert sample_prices().price_board([]) == []


def test_line_total():
    assert line_total(Decimal("2.40"), Decimal("12.5")) == Decimal("30.00")
    assert line_total(Decimal("1.33"), Decimal("3")) == Decimal("3.99")


def test_discount():
    assert apply_discount(Decimal("100.00"), Decimal(5)) == Decimal("95.00")
    assert apply_discount(Decimal("10.10"), Decimal(5)) == Decimal("9.60")
    with pytest.raises(ValueError):
        apply_discount(Decimal("1"), Decimal(120))
