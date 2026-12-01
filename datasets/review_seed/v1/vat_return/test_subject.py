from datetime import date
from decimal import Decimal

import pytest

from subject import VatLedger, VatReturn, quarter_bounds, settlement, vat_amount


def D(text):
    return Decimal(text)


Q1 = (date(2026, 1, 1), date(2026, 3, 31))


@pytest.fixture
def ledger():
    led = VatLedger()
    led.add("s1", date(2026, 1, 10), "sale", D("1000.00"), D("20"))
    led.add("s2", date(2026, 2, 15), "Sale", D("333.33"), D("20"))
    led.add("s3", date(2026, 3, 31), "sale", D("100.00"), D("5"))
    led.add("s4", date(2026, 4, 1), "sale", D("500.00"), D("20"))
    led.add("p1", date(2026, 1, 20), "purchase", D("400.00"), D("20"))
    led.add("p2", date(2026, 3, 1), " PURCHASE ", D("250.00"), D("20"), reverse_charge=True)
    led.add("c1", date(2026, 2, 20), "sale", D("-100.00"), D("20"))
    return led


def test_vat_amount_rounding():
    assert vat_amount(D("333.33"), D("20")) == D("66.67")
    assert vat_amount(D("0.125"), D("20")) == D("0.03")
    assert vat_amount(D("-0.125"), D("20")) == D("-0.03")
    assert vat_amount(D("0.12"), D("20")) == D("0.02")
    assert vat_amount(D("100"), D("0")) == D("0.00")


def test_quarter_bounds():
    assert quarter_bounds(2026, 1) == (date(2026, 1, 1), date(2026, 3, 31))
    assert quarter_bounds(2026, 2) == (date(2026, 4, 1), date(2026, 6, 30))
    assert quarter_bounds(2026, 3) == (date(2026, 7, 1), date(2026, 9, 30))
    assert quarter_bounds(2026, 4) == (date(2026, 10, 1), date(2026, 12, 31))
    with pytest.raises(ValueError):
        quarter_bounds(2026, 0)
    with pytest.raises(ValueError):
        quarter_bounds(2026, 5)


def test_add_normalizes_kind(ledger):
    assert ledger.transactions["s2"].kind == "sale"
    assert ledger.transactions["p2"].kind == "purchase"
    assert ledger.transactions["s2"].vat() == D("66.67")


def test_add_validation(ledger):
    with pytest.raises(ValueError):
        ledger.add("s1", date(2026, 1, 1), "sale", D("1"), D("20"))
    with pytest.raises(ValueError):
        ledger.add("x1", date(2026, 1, 1), "refund", D("1"), D("20"))
    with pytest.raises(ValueError):
        ledger.add("x2", date(2026, 1, 1), "sale", D("1"), D("15"))
    with pytest.raises(ValueError):
        ledger.add("x3", date(2026, 1, 1), "sale", D("0"), D("20"))
    with pytest.raises(ValueError):
        ledger.add("x4", date(2026, 1, 1), "sale", D("1"), D("20"), reverse_charge=True)
    assert len(ledger.transactions) == 7


def test_in_period_inclusive_and_sorted(ledger):
    ids = [tx.tx_id for tx in ledger.in_period(*Q1)]
    assert ids == ["s1", "p1", "s2", "c1", "p2", "s3"]
    edge = [tx.tx_id for tx in ledger.in_period(date(2026, 3, 31), date(2026, 4, 1))]
    assert edge == ["s3", "s4"]


def test_same_day_sorted_by_id():
    led = VatLedger()
    led.add("b", date(2026, 1, 5), "sale", D("1"), D("0"))
    led.add("a", date(2026, 1, 5), "sale", D("1"), D("0"))
    assert [tx.tx_id for tx in led.in_period(*Q1)] == ["a", "b"]


def test_quarter_return(ledger):
    ret = ledger.return_for(*Q1)
    assert ret == VatReturn(D("301.67"), D("130.00"), D("171.67"), 1333, 650)


def test_reverse_charge_counts_both_sides():
    led = VatLedger()
    led.add("p", date(2026, 1, 5), "purchase", D("250"), D("20"), reverse_charge=True)
    ret = led.return_for(*Q1)
    assert (ret.box1, ret.box4, ret.box5) == (D("50.00"), D("50.00"), D("0.00"))
    assert (ret.box6, ret.box7) == (0, 250)


def test_return_for_next_quarter(ledger):
    ret = ledger.return_for(*quarter_bounds(2026, 2))
    assert ret == VatReturn(D("100.00"), D("0.00"), D("100.00"), 500, 0)


def test_empty_return():
    ret = VatLedger().return_for(*Q1)
    assert ret == VatReturn(D("0"), D("0"), D("0"), 0, 0)


def test_box_truncation_toward_zero():
    led = VatLedger()
    led.add("a", date(2026, 1, 5), "sale", D("99.99"), D("0"))
    led.add("b", date(2026, 1, 6), "purchase", D("-1.50"), D("0"))
    ret = led.return_for(*Q1)
    assert ret.box6 == 99
    assert ret.box7 == -1


def test_refund_return():
    led = VatLedger()
    led.add("s", date(2026, 1, 5), "sale", D("100"), D("20"))
    led.add("p", date(2026, 1, 6), "purchase", D("300"), D("20"))
    ret = led.return_for(*Q1)
    assert ret.box5 == D("-40.00")
    assert settlement(ret) == ("refund", D("40.00"))


def test_settlement(ledger):
    assert settlement(ledger.return_for(*Q1)) == ("payable", D("171.67"))
    assert settlement(VatLedger().return_for(*Q1)) == ("nil", D("0.00"))


def test_sales_by_rate(ledger):
    result = ledger.sales_by_rate(*Q1)
    assert list(result) == [D("5"), D("20")]
    assert result == {D("5"): (D("100.00"), D("5.00")), D("20"): (D("1233.33"), D("246.67"))}


def test_sales_by_rate_excludes_purchases_and_empty(ledger):
    assert ledger.sales_by_rate(date(2026, 3, 1), date(2026, 3, 1)) == {}
    assert ledger.sales_by_rate(date(2027, 1, 1), date(2027, 3, 31)) == {}


def test_ledgers_do_not_share_transactions():
    a = VatLedger()
    b = VatLedger()
    a.add("x", date(2026, 1, 1), "sale", D("1"), D("20"))
    assert b.transactions == {}


def test_reduced_rate_vat_rounds_half_up():
    led = VatLedger()
    tx = led.add("r", date(2026, 1, 5), "sale", D("0.10"), D("5"))
    assert tx.vat() == D("0.01")
    assert led.return_for(*Q1).box1 == D("0.01")


def test_purchases_only_quarter_is_refund(ledger):
    led = VatLedger()
    led.add("p", date(2026, 7, 5), "purchase", D("100"), D("20"))
    ret = led.return_for(*quarter_bounds(2026, 3))
    assert ret == VatReturn(D("0.00"), D("20.00"), D("-20.00"), 0, 100)
    assert settlement(ret) == ("refund", D("20.00"))
