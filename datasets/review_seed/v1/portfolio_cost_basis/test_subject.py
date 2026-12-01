from decimal import Decimal

import pytest

from subject import Portfolio, Position, gain_percent, normalize_symbol


def D(text):
    return Decimal(text)


@pytest.fixture
def pf():
    p = Portfolio()
    p.buy("aapl", 10, D("100"), D("5"))
    p.buy("AAPL", 10, D("120"), D("5"))
    return p


def test_normalize_symbol():
    assert normalize_symbol(" aapl ") == "AAPL"
    assert normalize_symbol("brk.b") == "BRK.B"
    assert normalize_symbol("ABCDEF") == "ABCDEF"
    for bad in ("", "   ", "ABCDEFG", "AB1", "A-B"):
        with pytest.raises(ValueError):
            normalize_symbol(bad)


def test_position_average_cost():
    assert Position(3, D("31")).average_cost() == D("10.3333")
    assert Position(3, D("32")).average_cost() == D("10.6667")
    assert Position(0, D("0")).average_cost() == D("0")


def test_buy_returns_average_cost():
    p = Portfolio()
    assert p.buy("AAPL", 10, D("100"), D("5")) == D("100.5000")
    assert p.buy("aapl", 10, D("120"), D("5")) == D("110.5000")
    assert p.positions["AAPL"] == Position(20, D("2210"))
    assert p.trades == 2


def test_buy_errors():
    p = Portfolio()
    with pytest.raises(ValueError):
        p.buy("AAPL", 0, D("10"))
    with pytest.raises(ValueError):
        p.buy("AAPL", 1, D("0"))
    with pytest.raises(ValueError):
        p.buy("AAPL", 1, D("10"), D("-0.01"))
    assert p.positions == {}
    assert p.trades == 0
    p.buy("AAPL", 1, D("10"), D("0"))
    assert p.positions["AAPL"].total_cost == D("10")


def test_partial_sell_gain_and_remaining_cost(pf):
    assert pf.sell("AAPL", 5, D("130"), D("5")) == D("92.50")
    position = pf.positions["AAPL"]
    assert position.quantity == 15
    assert position.total_cost == D("1657.50")
    assert position.average_cost() == D("110.5000")
    assert pf.realized == D("92.50")


def test_full_sell_drops_position_and_accumulates(pf):
    pf.sell("AAPL", 5, D("130"), D("5"))
    assert pf.sell("aapl", 15, D("100")) == D("-157.50")
    assert "AAPL" not in pf.positions
    assert pf.realized == D("-65.00")
    assert pf.trades == 4


def test_proportional_cost_rounding():
    p = Portfolio()
    p.buy("X", 3, D("10"), D("1"))
    assert p.sell("X", 1, D("12")) == D("1.67")
    assert p.positions["X"].total_cost == D("20.67")
    assert p.sell("X", 2, D("12")) == D("3.33")
    assert p.realized == D("5.00")


def test_sell_errors(pf):
    with pytest.raises(KeyError):
        pf.sell("MSFT", 1, D("10"))
    with pytest.raises(ValueError):
        pf.sell("AAPL", 21, D("10"))
    with pytest.raises(ValueError):
        pf.sell("AAPL", 0, D("10"))
    with pytest.raises(ValueError):
        pf.sell("AAPL", 1, D("0"))
    with pytest.raises(ValueError):
        pf.sell("AAPL", 1, D("10"), D("-1"))
    assert pf.positions["AAPL"].quantity == 20
    assert pf.realized == D("0.00")
    assert pf.trades == 2


def test_sell_all_shares_exactly(pf):
    assert pf.sell("AAPL", 20, D("110.5")) == D("0.00")
    assert pf.holdings() == []


def test_split(pf):
    assert pf.split("aapl", 2, 1) == 40
    position = pf.positions["AAPL"]
    assert position.total_cost == D("2210")
    assert position.average_cost() == D("55.2500")
    assert pf.split("AAPL", 3, 2) == 60


def test_split_errors(pf):
    with pytest.raises(ValueError):
        pf.split("AAPL", 1, 3)
    with pytest.raises(ValueError):
        pf.split("AAPL", 0, 1)
    with pytest.raises(ValueError):
        pf.split("AAPL", 1, 0)
    with pytest.raises(KeyError):
        pf.split("MSFT", 2, 1)
    assert pf.positions["AAPL"].quantity == 20
    assert pf.split("AAPL", 1, 4) == 5


def test_holdings_sorted(pf):
    pf.buy("MSFT", 2, D("300"))
    pf.buy("AMZN", 1, D("150"))
    assert pf.holdings() == [("AAPL", 20), ("AMZN", 1), ("MSFT", 2)]


def test_market_value_and_unrealized(pf):
    pf.buy("MSFT", 2, D("300"), D("1"))
    prices = {"AAPL": D("130"), "MSFT": D("290.25")}
    assert pf.market_value(prices) == D("3180.50")
    assert pf.unrealized(prices) == {"AAPL": D("390.00"), "MSFT": D("-20.50")}
    assert list(pf.unrealized(prices)) == ["AAPL", "MSFT"]


def test_market_value_missing_price_and_empty(pf):
    with pytest.raises(KeyError):
        pf.market_value({"MSFT": D("1")})
    assert Portfolio().market_value({}) == D("0")
    assert Portfolio().unrealized({}) == {}


def test_gain_percent():
    assert gain_percent(D("100"), D("110")) == D("10.00")
    assert gain_percent(D("110"), D("100")) == D("-9.09")
    assert gain_percent(D("3"), D("4")) == D("33.33")
    assert gain_percent(D("8"), D("8.0004")) == D("0.01")
    with pytest.raises(ValueError):
        gain_percent(D("0"), D("5"))


def test_portfolios_do_not_share_positions():
    a = Portfolio()
    b = Portfolio()
    a.buy("AAPL", 1, D("10"))
    assert b.positions == {}
    assert b.realized == D("0.00")


def test_fee_raises_average_cost():
    p = Portfolio()
    assert p.buy("X", 4, D("10"), D("2")) == D("10.5000")
    assert p.buy("Y", 4, D("10")) == D("10.0000")


def test_realized_accumulates_across_symbols():
    p = Portfolio()
    p.buy("A", 2, D("10"))
    p.buy("B", 2, D("20"))
    assert p.sell("a", 1, D("15")) == D("5.00")
    assert p.sell("B", 2, D("18"), D("1")) == D("-5.00")
    assert p.realized == D("0.00")
    assert p.holdings() == [("A", 1)]
    assert p.positions["A"].total_cost == D("10.00")
