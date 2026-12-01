from decimal import Decimal

import pytest

from subject import (
    Row,
    balance_after,
    interest_saved,
    monthly_payment,
    monthly_rate,
    schedule,
    to_cents,
    total_interest,
    yearly_summary,
)


def D(text):
    return Decimal(text)


def test_to_cents():
    assert to_cents(D("1.005")) == D("1.01")
    assert to_cents(D("1.0049")) == D("1.00")


def test_monthly_rate():
    assert monthly_rate(D("12")) == D("0.01")
    assert monthly_rate(D("0")) == D("0")
    with pytest.raises(ValueError):
        monthly_rate(D("-0.1"))


def test_monthly_payment_known_values():
    assert monthly_payment(D("100000"), D("6"), 30) == D("599.55")
    assert monthly_payment(D("200000"), D("5"), 30) == D("1073.64")
    assert monthly_payment(D("1200"), D("12"), 1) == D("106.62")


def test_monthly_payment_zero_rate():
    assert monthly_payment(D("1200"), D("0"), 1) == D("100.00")
    assert monthly_payment(D("1000"), D("0"), 1) == D("83.33")
    assert monthly_payment(D("1000"), D("0"), 2) == D("41.67")


def test_monthly_payment_errors():
    with pytest.raises(ValueError):
        monthly_payment(D("0"), D("5"), 30)
    with pytest.raises(ValueError):
        monthly_payment(D("1000"), D("5"), 0)
    with pytest.raises(ValueError):
        monthly_payment(D("1000"), D("-1"), 1)
    assert monthly_payment(D("0.01"), D("0"), 1) == D("0.00")


def test_schedule_first_rows():
    rows = schedule(D("1200"), D("12"), 1)
    assert rows[0] == Row(1, D("106.62"), D("12.00"), D("94.62"), D("1105.38"))
    assert rows[1] == Row(2, D("106.62"), D("11.05"), D("95.57"), D("1009.81"))
    assert rows[2].interest == D("10.10")


def test_schedule_last_row_absorbs_rounding():
    rows = schedule(D("1200"), D("12"), 1)
    assert len(rows) == 12
    assert rows[-1] == Row(12, D("106.60"), D("1.06"), D("105.54"), D("0.00"))
    assert sum(r.principal for r in rows) == D("1200")


def test_zero_rate_schedule_final_payment():
    rows = schedule(D("1000"), D("0"), 1)
    assert len(rows) == 12
    assert rows[10].balance == D("83.37")
    assert rows[-1].payment == D("83.37")
    assert total_interest(rows) == D("0")


def test_thirty_year_totals():
    rows = schedule(D("100000"), D("6"), 30)
    assert len(rows) == 360
    assert rows[0].interest == D("500.00")
    assert rows[-1] == Row(360, D("600.00"), D("2.99"), D("597.01"), D("0.00"))
    assert total_interest(rows) == D("115838.45")


def test_extra_payment_shortens_loan():
    rows = schedule(D("1200"), D("12"), 1, D("100"))
    assert len(rows) == 7
    assert rows[0] == Row(1, D("206.62"), D("12.00"), D("194.62"), D("1005.38"))
    assert rows[-1] == Row(7, D("2.72"), D("0.03"), D("2.69"), D("0.00"))
    assert total_interest(rows) == D("42.44")


def test_extra_payment_exact_payoff():
    rows = schedule(D("1200"), D("0"), 1, D("100"))
    assert len(rows) == 6
    assert [r.principal for r in rows] == [D("200.00")] * 6
    assert rows[-1].balance == D("0.00")


def test_extra_payment_negative():
    with pytest.raises(ValueError):
        schedule(D("1200"), D("12"), 1, D("-1"))


def test_long_loan_with_extra():
    rows = schedule(D("100000"), D("6"), 30, D("200"))
    assert len(rows) == 197
    assert total_interest(rows) == D("57386.79")


def test_total_interest_empty():
    assert total_interest([]) == D("0")


def test_balance_after_bounds():
    rows = schedule(D("1200"), D("12"), 1)
    assert balance_after(rows, 1) == D("1105.38")
    assert balance_after(rows, 11) == D("105.54")
    assert balance_after(rows, 12) == D("0.00")
    with pytest.raises(IndexError):
        balance_after(rows, 0)
    with pytest.raises(IndexError):
        balance_after(rows, 13)


def test_interest_saved():
    assert interest_saved(D("1200"), D("12"), 1, D("100")) == D("36.98")
    assert interest_saved(D("1200"), D("12"), 1, D("0")) == D("0")
    assert interest_saved(D("100000"), D("6"), 30, D("200")) == D("58451.66")


def test_yearly_summary():
    rows = schedule(D("10000"), D("6"), 2)
    assert rows[0].payment == D("443.21")
    assert yearly_summary(rows) == [
        (1, D("468.05"), D("4850.47")),
        (2, D("168.89"), D("5149.53")),
    ]


def test_yearly_summary_partial_year_and_empty():
    rows = schedule(D("1200"), D("0"), 2)
    assert len(rows) == 24
    rows_extra = schedule(D("1300"), D("0"), 2, D("50"))
    assert len(rows_extra) == 13
    summary = yearly_summary(rows_extra)
    assert summary == [(1, D("0"), D("1250.04")), (2, D("0"), D("49.96"))]
    assert yearly_summary([]) == []
