from decimal import Decimal

import pytest

from subject import (
    RateTable,
    convert_all,
    minor_units,
    normalize_code,
    parse_money,
    rate_change_percent,
    round_to_currency,
)


@pytest.fixture
def table():
    t = RateTable(" eur ")
    t.set_rate("USD", "1.10")
    t.set_rate("jpy", "160")
    t.set_rate("GBP", "0.85")
    t.set_rate("KWD", "0.34")
    return t


def test_normalize_code():
    assert normalize_code(" usd ") == "USD"
    for bad in ("US", "USDT", "US1", "   "):
        with pytest.raises(ValueError):
            normalize_code(bad)


def test_minor_units():
    assert minor_units("JPY") == 0
    assert minor_units("kwd") == 3
    assert minor_units("USD") == 2


def test_round_to_currency_half_even():
    assert round_to_currency(Decimal("2.345"), "USD") == Decimal("2.34")
    assert round_to_currency(Decimal("2.355"), "USD") == Decimal("2.36")
    assert round_to_currency(Decimal("2.5"), "JPY") == Decimal("2")
    assert round_to_currency(Decimal("3.5"), "JPY") == Decimal("4")
    assert str(round_to_currency(Decimal("1.2345"), "KWD")) == "1.234"


def test_parse_money_both_orders():
    assert parse_money("12.50 usd") == (Decimal("12.50"), "USD")
    assert parse_money("EUR 3") == (Decimal("3"), "EUR")
    assert parse_money(" 1,250.00   gbp ") == (Decimal("1250.00"), "GBP")


def test_parse_money_errors():
    for bad in ("12.50", "12 USD extra", "abc usd", ""):
        with pytest.raises(ValueError):
            parse_money(bad)


def test_base_and_initial_state():
    t = RateTable("usd")
    assert t.base == "USD"
    assert t.rate("USD") == Decimal(1)
    assert t.updates == 0
    assert t.currencies() == ["USD"]


def test_set_rate_returns_previous_and_counts():
    t = RateTable("EUR")
    assert t.set_rate("USD", "1.10") is None
    assert t.set_rate("usd", "1.12") == Decimal("1.10")
    assert t.rate("USD") == Decimal("1.12")
    assert t.updates == 2


def test_set_rate_rejects_bad_values_without_counting():
    t = RateTable("EUR")
    with pytest.raises(ValueError):
        t.set_rate("EUR", "2")
    with pytest.raises(ValueError):
        t.set_rate("USD", "0")
    with pytest.raises(ValueError):
        t.set_rate("USD", "-1")
    assert t.updates == 0
    t.set_rate("USD", "0.0001")
    assert t.updates == 1


def test_rate_unknown(table):
    assert table.rate("gbp") == Decimal("0.85")
    with pytest.raises(KeyError):
        table.rate("CHF")


def test_cross_rate_direction(table):
    assert table.cross_rate("EUR", "JPY") == Decimal("160")
    assert table.cross_rate("JPY", "EUR") == Decimal("0.00625")
    assert table.cross_rate("GBP", "EUR") == Decimal(1) / Decimal("0.85")
    assert table.cross_rate("USD", "USD") == Decimal(1)


def test_convert_from_and_to_base(table):
    assert table.convert(Decimal("100"), "EUR", "USD") == Decimal("110.00")
    assert table.convert(Decimal("110"), "USD", "EUR") == Decimal("100.00")
    assert str(table.convert(Decimal("10"), "EUR", "KWD")) == "3.400"


def test_convert_between_non_base(table):
    assert str(table.convert(Decimal("11"), "USD", "JPY")) == "1600"
    assert table.convert(Decimal("1"), "USD", "JPY") == Decimal("145")
    assert table.convert(Decimal("10"), "GBP", "USD") == Decimal("12.94")
    assert table.convert(Decimal("10"), "USD", "GBP") == Decimal("7.73")


def test_convert_fee_boundaries(table):
    assert table.convert(Decimal("100"), "EUR", "USD", "2") == Decimal("107.80")
    assert table.convert(Decimal("100"), "EUR", "USD", "0") == Decimal("110.00")
    assert table.convert(Decimal("100"), "EUR", "USD", "100") == Decimal("0.00")
    with pytest.raises(ValueError):
        table.convert(Decimal("100"), "EUR", "USD", "100.01")
    with pytest.raises(ValueError):
        table.convert(Decimal("100"), "EUR", "USD", "-0.5")


def test_convert_amount_boundary(table):
    assert table.convert(Decimal("0"), "EUR", "USD") == Decimal("0.00")
    with pytest.raises(ValueError):
        table.convert(Decimal("-0.01"), "EUR", "USD")
    with pytest.raises(KeyError):
        table.convert(Decimal("1"), "EUR", "CHF")


def test_currencies_order(table):
    assert table.currencies() == ["EUR", "GBP", "JPY", "KWD", "USD"]


def test_convert_all_rounds_once(table):
    items = [(Decimal("1"), "USD"), (Decimal("1"), "usd"), (Decimal("1"), "USD")]
    assert convert_all(table, items, "JPY") == Decimal("436")
    assert convert_all(table, [(Decimal("10"), "EUR"), (Decimal("11"), "USD")], "EUR") == Decimal("20.00")


def test_convert_all_empty_and_negative(table):
    assert str(convert_all(table, [], "JPY")) == "0"
    assert str(convert_all(table, [], "USD")) == "0.00"
    with pytest.raises(ValueError):
        convert_all(table, [(Decimal("-1"), "USD")], "EUR")


def test_rate_change_percent():
    assert rate_change_percent(Decimal("1.10"), Decimal("1.21")) == Decimal("10.00")
    assert rate_change_percent(Decimal("3"), Decimal("2")) == Decimal("-33.33")
    assert rate_change_percent(Decimal("2"), Decimal("3")) == Decimal("50.00")
    assert rate_change_percent(Decimal("8"), Decimal("8.0004")) == Decimal("0.01")


def test_rate_change_percent_bad_old():
    with pytest.raises(ValueError):
        rate_change_percent(Decimal("0"), Decimal("1"))
    with pytest.raises(ValueError):
        rate_change_percent(Decimal("-1"), Decimal("1"))


def test_tables_do_not_share_rates():
    a = RateTable("EUR")
    b = RateTable("EUR")
    a.set_rate("USD", "1.1")
    with pytest.raises(KeyError):
        b.rate("USD")
    assert b.updates == 0
