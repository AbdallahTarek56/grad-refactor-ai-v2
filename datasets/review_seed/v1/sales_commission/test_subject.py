from datetime import date
from decimal import Decimal

import pytest

from subject import CommissionBook, attainment, commission, commission_bands

Q_START = date(2026, 10, 1)
Q_END = date(2026, 12, 31)
QUOTA = Decimal("100000")
RATE = Decimal("0.05")


def D(text):
    return Decimal(text)


@pytest.fixture
def book():
    b = CommissionBook()
    b.add_deal("d1", "Ann", D("60000"), date(2026, 10, 1))
    b.add_deal("d2", " ANN ", D("50000"), date(2026, 12, 31))
    b.add_deal("d3", "bob", D("120000"), date(2026, 11, 15))
    b.add_deal("d4", "Cy", D("110000"), date(2026, 11, 20))
    b.add_deal("d5", "ann", D("30000"), date(2027, 1, 1))
    b.add_deal("d6", "bob", D("5000"), date(2026, 9, 30))
    return b


def test_attainment_rounding():
    assert attainment(D("50000"), QUOTA) == D("50.0")
    assert attainment(D("2"), D("3")) == D("66.7")
    assert attainment(D("1"), D("3")) == D("33.3")
    assert attainment(D("1"), D("16")) == D("6.3")
    assert attainment(D("0"), QUOTA) == D("0.0")


def test_attainment_errors():
    with pytest.raises(ValueError):
        attainment(D("1"), D("0"))
    with pytest.raises(ValueError):
        attainment(D("-1"), QUOTA)


def test_commission_bands():
    assert commission_bands(D("1000")) == [
        (D("0"), D("1000"), D("1")),
        (D("1000"), D("1500"), D("1.5")),
        (D("1500"), None, D("2")),
    ]


def test_gate_boundary():
    assert commission(D("49999.99"), QUOTA, RATE) == D("0.00")
    assert commission(D("50000"), QUOTA, RATE) == D("2500.00")
    assert commission(D("0"), QUOTA, RATE) == D("0.00")


def test_gate_uses_exact_ratio_not_rounded_attainment():
    assert attainment(D("49999"), QUOTA) == D("50.0")
    assert commission(D("49999"), QUOTA, RATE) == D("0.00")


def test_commission_at_and_above_quota():
    assert commission(D("100000"), QUOTA, RATE) == D("5000.00")
    assert commission(D("120000"), QUOTA, RATE) == D("6500.00")
    assert commission(D("150000"), QUOTA, RATE) == D("8750.00")
    assert commission(D("160000"), QUOTA, RATE) == D("9750.00")


def test_commission_rounds_half_up():
    assert commission(D("50000.10"), QUOTA, RATE) == D("2500.01")


def test_commission_rate_bounds():
    assert commission(D("100"), D("100"), D("1")) == D("100.00")
    assert commission(D("100"), D("100"), D("0")) == D("0.00")
    with pytest.raises(ValueError):
        commission(D("100"), D("100"), D("1.01"))
    with pytest.raises(ValueError):
        commission(D("100"), D("100"), D("-0.01"))


def test_commission_argument_order():
    assert commission(D("80000"), D("60000"), RATE) == D("4500.00")
    assert commission(D("60000"), D("80000"), RATE) == D("3000.00")


def test_add_deal_normalizes_rep(book):
    assert book.deals["d2"].rep == "ann"
    assert book.deals["d4"].rep == "cy"


def test_add_deal_errors(book):
    with pytest.raises(ValueError):
        book.add_deal("d1", "ann", D("5"), Q_START)
    with pytest.raises(ValueError):
        book.add_deal("d9", "ann", D("0"), Q_START)
    assert len(book.deals) == 6


def test_sales_for_inclusive_period(book):
    assert book.sales_for("Ann", Q_START, Q_END) == D("110000")
    assert book.sales_for("BOB", Q_START, Q_END) == D("120000")
    assert book.sales_for("bob", date(2026, 9, 30), Q_END) == D("125000")
    assert book.sales_for("ann", date(2026, 10, 2), date(2026, 12, 30)) == D("0")
    assert book.sales_for("nobody", Q_START, Q_END) == D("0")


def test_payout(book):
    assert book.payout("ann", Q_START, Q_END, QUOTA, RATE) == D("5750.00")
    assert book.payout("bob", Q_START, Q_END, QUOTA, RATE) == D("6500.00")


def test_cancel_updates_sales_and_payout(book):
    assert book.cancel("d1") == D("60000")
    assert book.deals["d1"].cancelled is True
    assert book.sales_for("ann", Q_START, Q_END) == D("50000")
    assert book.payout("ann", Q_START, Q_END, QUOTA, RATE) == D("2500.00")


def test_cancel_errors(book):
    book.cancel("d1")
    with pytest.raises(RuntimeError):
        book.cancel("d1")
    with pytest.raises(KeyError):
        book.cancel("zz")


def test_leaderboard_order(book):
    assert book.leaderboard(Q_START, Q_END) == [
        ("bob", D("120000")),
        ("ann", D("110000")),
        ("cy", D("110000")),
    ]


def test_leaderboard_after_cancel(book):
    book.cancel("d1")
    book.cancel("d4")
    assert book.leaderboard(Q_START, Q_END) == [("bob", D("120000")), ("ann", D("50000"))]


def test_leaderboard_empty_period(book):
    assert book.leaderboard(date(2025, 1, 1), date(2025, 12, 31)) == []


def test_books_do_not_share_deals():
    a = CommissionBook()
    b = CommissionBook()
    a.add_deal("x", "ann", D("1"), Q_START)
    assert b.deals == {}
