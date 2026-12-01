from datetime import date
from decimal import Decimal

import pytest

from subject import (
    DividendRecord,
    DripAccount,
    net_dividend,
    project_drip,
    shares_purchasable,
    to_cents,
)

MAR = date(2026, 3, 15)
JUN = date(2026, 6, 15)


def D(text):
    return Decimal(text)


def test_to_cents():
    assert to_cents(D("2.345")) == D("2.35")
    assert to_cents(D("2.344")) == D("2.34")


def test_net_dividend():
    assert net_dividend(D("100"), D("0.25"), D("15")) == (D("25.00"), D("3.75"), D("21.25"))
    assert net_dividend(D("33.3333"), D("0.1234"), D("15")) == (D("4.11"), D("0.62"), D("3.49"))
    assert net_dividend(D("100"), D("0.25"), D("0")) == (D("25.00"), D("0.00"), D("25.00"))
    assert net_dividend(D("100"), D("0.25"), D("100")) == (D("25.00"), D("25.00"), D("0.00"))


def test_net_dividend_bad_withholding():
    with pytest.raises(ValueError):
        net_dividend(D("100"), D("0.25"), D("100.01"))
    with pytest.raises(ValueError):
        net_dividend(D("100"), D("0.25"), D("-1"))


def test_shares_purchasable():
    assert shares_purchasable(D("21.25"), D("50")) == D("0.4250")
    assert shares_purchasable(D("100"), D("30")) == D("3.3333")
    assert shares_purchasable(D("100"), D("30"), fractional=False) == D("3")
    assert shares_purchasable(D("21.25"), D("50"), fractional=False) == D("0")
    assert shares_purchasable(D("0"), D("50")) == D("0")


def test_shares_purchasable_errors():
    with pytest.raises(ValueError):
        shares_purchasable(D("10"), D("0"))
    with pytest.raises(ValueError):
        shares_purchasable(D("-1"), D("10"))


def test_fractional_reinvestment():
    acct = DripAccount(D("100"), D("15"))
    record = acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert record == DividendRecord(MAR, D("25.00"), D("3.75"), D("0.4250"), D("0.00"))
    assert acct.shares == D("100.4250")
    second = acct.receive_dividend(JUN, D("0.25"), D("40"))
    assert (second.gross, second.tax, second.shares_bought) == (D("25.11"), D("3.77"), D("0.5335"))
    assert acct.shares == D("100.9585")
    assert acct.cash == D("0.00")


def test_whole_share_plan_keeps_residual_cash():
    acct = DripAccount(D("100"), D("15"), fractional=False)
    first = acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert first.shares_bought == D("0")
    assert acct.cash == D("21.25")
    second = acct.receive_dividend(JUN, D("0.25"), D("40"))
    assert second.shares_bought == D("1")
    assert acct.cash == D("2.50")
    assert acct.shares == D("101")


def test_min_reinvest_inclusive():
    below = DripAccount(D("100"), D("15"), min_reinvest=D("21.26"))
    below.receive_dividend(MAR, D("0.25"), D("50"))
    assert below.shares == D("100")
    assert below.cash == D("21.25")
    exact = DripAccount(D("100"), D("15"), min_reinvest=D("21.25"))
    exact.receive_dividend(MAR, D("0.25"), D("50"))
    assert exact.shares == D("100.4250")


def test_cash_accumulates_until_minimum():
    acct = DripAccount(D("100"), min_reinvest=D("40"))
    acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert acct.cash == D("25.00")
    acct.receive_dividend(JUN, D("0.25"), D("10"))
    assert acct.shares == D("105.0000")
    assert acct.cash == D("0.00")


def test_cost_rounded_half_up_to_cents():
    acct = DripAccount(D("100"), D("15"))
    acct.receive_dividend(MAR, D("0.25"), D("33"))
    assert acct.shares == D("100.6439")
    assert acct.cash == D("0.00")
    acct2 = DripAccount(D("10"), min_reinvest=D("0"))
    acct2.receive_dividend(MAR, D("0.30"), D("1.6"))
    assert acct2.shares == D("11.8750")
    assert acct2.cash == D("0.00")


def test_date_order_enforced():
    acct = DripAccount(D("100"))
    acct.receive_dividend(JUN, D("0.25"), D("50"))
    with pytest.raises(ValueError):
        acct.receive_dividend(JUN, D("0.25"), D("50"))
    with pytest.raises(ValueError):
        acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert len(acct.history) == 1


def test_totals():
    acct = DripAccount(D("100"), D("15"))
    assert acct.total_gross() == D("0")
    assert acct.total_tax() == D("0")
    acct.receive_dividend(MAR, D("0.25"), D("50"))
    acct.receive_dividend(JUN, D("0.25"), D("40"))
    assert acct.total_gross() == D("50.11")
    assert acct.total_tax() == D("7.52")
    assert acct.shares_from_dividends() == D("0.9585")


def test_value():
    acct = DripAccount(D("100"), fractional=False)
    acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert acct.value(D("50")) == D("5025.00")
    assert DripAccount(D("1.2345")).value(D("10")) == D("12.35")


def test_project_drip():
    assert project_drip(D("100"), D("0.25"), D("50"), 2, D("15")) == D("100.8518")
    assert project_drip(D("100"), D("0.25"), D("50"), 1) == D("100.5000")
    assert project_drip(D("100"), D("0.25"), D("50"), 0) == D("100")
    with pytest.raises(ValueError):
        project_drip(D("100"), D("0.25"), D("50"), -1)


def test_accounts_do_not_share_history():
    a = DripAccount(D("1"))
    b = DripAccount(D("1"))
    a.receive_dividend(MAR, D("10"), D("1"))
    assert b.history == []
    assert b.cash == D("0.00")


def test_record_is_appended_to_history():
    acct = DripAccount(D("100"))
    record = acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert acct.history == [record]
    assert record.cash_after == acct.cash


def test_bad_withholding_changes_nothing():
    acct = DripAccount(D("100"), D("101"))
    with pytest.raises(ValueError):
        acct.receive_dividend(MAR, D("0.25"), D("50"))
    assert acct.history == []
    assert acct.cash == D("0.00")
    assert acct.shares == D("100")


def test_whole_shares_exact_boundary():
    assert shares_purchasable(D("100"), D("50"), fractional=False) == D("2")
    assert shares_purchasable(D("99.99"), D("50"), fractional=False) == D("1")
    assert shares_purchasable(D("0.0049"), D("1")) == D("0.0049")
    assert shares_purchasable(D("0.00009"), D("1")) == D("0.0000")
