from datetime import date
from decimal import Decimal

import pytest

from subject import (
    Loan,
    compound_amount,
    days_between,
    effective_annual_rate,
    simple_interest,
    to_cents,
)

START = date(2026, 1, 1)


def D(text):
    return Decimal(text)


def make_loan():
    return Loan(D("10000"), D("7.3"), START)


def test_to_cents():
    assert to_cents(D("0.005")) == D("0.01")
    assert to_cents(D("0.0049")) == D("0.00")


def test_days_between_actual():
    assert days_between(START, date(2027, 1, 1)) == 365
    assert days_between(date(2028, 1, 1), date(2029, 1, 1), "act/365") == 366
    assert days_between(START, START) == 0


def test_days_between_30_360():
    assert days_between(date(2026, 1, 31), date(2026, 2, 28), "30/360") == 28
    assert days_between(date(2026, 1, 30), date(2026, 3, 31), "30/360") == 60
    assert days_between(date(2026, 1, 15), date(2026, 3, 31), "30/360") == 76
    assert days_between(date(2026, 1, 31), date(2026, 3, 31), "30/360") == 60
    assert days_between(date(2025, 12, 1), date(2026, 1, 1), " 30/360 ") == 30


def test_days_between_errors():
    with pytest.raises(ValueError):
        days_between(date(2026, 1, 2), START)
    with pytest.raises(ValueError):
        days_between(START, START, "ACT/ACT")


def test_simple_interest():
    assert simple_interest(D("1000"), D("5"), 73) == D("10.00")
    assert simple_interest(D("1000"), D("5"), 72, 360) == D("10.00")
    assert simple_interest(D("1000"), D("5"), 1) == D("0.14")
    assert simple_interest(D("365"), D("0.5"), 1) == D("0.01")
    assert simple_interest(D("1000"), D("5"), 0) == D("0.00")


def test_simple_interest_errors():
    with pytest.raises(ValueError):
        simple_interest(D("1000"), D("5"), -1)
    with pytest.raises(ValueError):
        simple_interest(D("1000"), D("5"), 10, 366)


def test_compound_amount():
    assert compound_amount(D("1000"), D("12"), 1, 12) == D("1126.83")
    assert compound_amount(D("1000"), D("10"), 2, 1) == D("1210.00")
    assert compound_amount(D("1000"), D("10"), 1, 2) == D("1102.50")
    assert compound_amount(D("1000"), D("10"), 1, 4) == D("1103.81")
    assert compound_amount(D("1000"), D("10"), 0, 12) == D("1000.00")


def test_compound_amount_errors():
    with pytest.raises(ValueError):
        compound_amount(D("1000"), D("10"), 1, 3)
    with pytest.raises(ValueError):
        compound_amount(D("1000"), D("10"), -1, 12)


def test_effective_annual_rate():
    assert effective_annual_rate(D("12"), 12) == D("12.6825")
    assert effective_annual_rate(D("10"), 1) == D("10.0000")
    assert effective_annual_rate(D("10"), 2) == D("10.2500")
    with pytest.raises(ValueError):
        effective_annual_rate(D("10"), 6)


def test_loan_constructor():
    loan = Loan(D("500.005"), D("5"), START, " 30/360 ")
    assert loan.principal == D("500.01")
    assert loan.convention == "30/360"
    with pytest.raises(ValueError):
        Loan(D("0"), D("5"), START)
    with pytest.raises(ValueError):
        Loan(D("100"), D("5"), START, "ACT/ACT")


def test_accrue_to():
    loan = make_loan()
    assert loan.accrue_to(date(2026, 1, 11)) == D("20.00")
    assert loan.accrue_to(date(2026, 1, 11)) == D("0.00")
    assert loan.accrued == D("20.00")
    assert loan.last_date == date(2026, 1, 11)
    with pytest.raises(ValueError):
        loan.accrue_to(date(2026, 1, 10))


def test_accrue_30_360_loan():
    loan = Loan(D("3600"), D("10"), date(2026, 1, 31), "30/360")
    assert loan.accrue_to(date(2026, 2, 28)) == D("28.00")


def test_pay_interest_first():
    loan = make_loan()
    loan.accrue_to(date(2026, 1, 11))
    assert loan.pay(date(2026, 1, 31), D("500")) == (D("60.00"), D("440.00"))
    assert loan.principal == D("9560.00")
    assert loan.accrued == D("0.00")
    assert loan.payments == [(date(2026, 1, 31), D("500"))]


def test_pay_less_than_interest():
    loan = make_loan()
    assert loan.pay(date(2026, 1, 11), D("10")) == (D("10"), D("0"))
    assert loan.accrued == D("10.00")
    assert loan.principal == D("10000.00")


def test_payoff_amount_does_not_mutate():
    loan = make_loan()
    loan.pay(date(2026, 1, 31), D("500"))
    assert loan.payoff_amount(date(2026, 2, 10)) == D("9579.12")
    assert loan.accrued == D("0.00")
    assert loan.last_date == date(2026, 1, 31)


def test_pay_off_exactly_and_overpay():
    loan = make_loan()
    loan.pay(date(2026, 1, 31), D("500"))
    with pytest.raises(ValueError):
        loan.pay(date(2026, 2, 10), D("9579.13"))
    assert loan.last_date == date(2026, 1, 31)
    assert len(loan.payments) == 1
    assert loan.is_paid_off() is False
    assert loan.pay(date(2026, 2, 10), D("9579.12")) == (D("19.12"), D("9560.00"))
    assert loan.is_paid_off() is True


def test_pay_rejects_non_positive():
    loan = make_loan()
    with pytest.raises(ValueError):
        loan.pay(date(2026, 1, 5), D("0"))
    with pytest.raises(ValueError):
        loan.pay(date(2026, 1, 5), D("-1"))
    assert loan.payments == []


def test_capitalize_compounds():
    loan = make_loan()
    assert loan.capitalize(date(2026, 1, 11)) == D("20.00")
    assert loan.principal == D("10020.00")
    assert loan.accrued == D("0.00")
    assert loan.accrue_to(date(2026, 1, 21)) == D("20.04")


def test_loans_do_not_share_payments():
    a = make_loan()
    b = make_loan()
    a.pay(date(2026, 1, 11), D("5"))
    assert b.payments == []
    assert b.accrued == D("0.00")
