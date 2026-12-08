from decimal import Decimal

import pytest

from subject import TaxSchedule, personal_allowance, taxable_income, to_cents


def D(text):
    return Decimal(text)


@pytest.fixture
def sched():
    return TaxSchedule([(0, 0), (10000, 10), (40000, 20), (100000, 40)])


def test_to_cents():
    assert to_cents(D("0.005")) == D("0.01")
    assert to_cents(D("0.004")) == D("0.00")


def test_schedule_validation():
    with pytest.raises(ValueError):
        TaxSchedule([])
    with pytest.raises(ValueError):
        TaxSchedule([(1, 0), (100, 10)])
    with pytest.raises(ValueError):
        TaxSchedule([(0, 0), (100, 10), (100, 20)])
    with pytest.raises(ValueError):
        TaxSchedule([(0, 0), (100, 10), (50, 20)])
    with pytest.raises(ValueError):
        TaxSchedule([(0, 101)])
    with pytest.raises(ValueError):
        TaxSchedule([(0, -1)])
    assert TaxSchedule([(0, 100)]).brackets == [(D("0"), D("100"))]


def test_tax_at_bracket_bounds(sched):
    assert sched.tax(D("0")) == D("0")
    assert sched.tax(D("5000")) == D("0")
    assert sched.tax(D("10000")) == D("0")
    assert sched.tax(D("10001")) == D("0.10")
    assert sched.tax(D("40000")) == D("3000.00")
    assert sched.tax(D("40001")) == D("3000.20")


def test_tax_higher_incomes(sched):
    assert sched.tax(D("50000")) == D("5000.00")
    assert sched.tax(D("100000")) == D("15000.00")
    assert sched.tax(D("150000")) == D("35000.00")


def test_tax_rounding_per_bracket(sched):
    assert sched.tax(D("10000.05")) == D("0.01")
    assert sched.tax(D("10000.04")) == D("0.00")


def test_breakdown(sched):
    assert sched.breakdown(D("50000")) == [
        (D("0"), D("10000"), D("10000"), D("0.00")),
        (D("10000"), D("40000"), D("30000"), D("3000.00")),
        (D("40000"), D("100000"), D("10000"), D("2000.00")),
    ]
    assert sched.breakdown(D("0")) == []
    assert sched.breakdown(D("10000")) == [(D("0"), D("10000"), D("10000"), D("0.00"))]


def test_breakdown_top_bracket_open(sched):
    rows = sched.breakdown(D("120000"))
    assert rows[-1] == (D("100000"), None, D("20000"), D("8000.00"))
    assert len(rows) == 4


def test_negative_income(sched):
    with pytest.raises(ValueError):
        sched.tax(D("-1"))


def test_marginal_rate(sched):
    assert sched.marginal_rate(D("0")) == D("0")
    assert sched.marginal_rate(D("10000")) == D("0")
    assert sched.marginal_rate(D("10000.01")) == D("10")
    assert sched.marginal_rate(D("40000")) == D("10")
    assert sched.marginal_rate(D("40001")) == D("20")
    assert sched.marginal_rate(D("1000000")) == D("40")


def test_effective_rate(sched):
    assert sched.effective_rate(D("50000")) == D("10.00")
    assert sched.effective_rate(D("15000")) == D("3.33")
    assert sched.effective_rate(D("0")) == D("0")
    assert sched.effective_rate(D("150000")) == D("23.33")


def test_gross_for_net(sched):
    assert sched.gross_for_net(D("0")) == 0
    assert sched.gross_for_net(D("9000")) == 9000
    assert sched.gross_for_net(D("10000")) == 10000
    assert sched.gross_for_net(D("37000")) == 40000
    assert sched.gross_for_net(D("37001")) == 40002


def test_gross_for_net_errors(sched):
    with pytest.raises(ValueError):
        sched.gross_for_net(D("-1"))
    with pytest.raises(ValueError):
        TaxSchedule([(0, 0), (100, 100)]).gross_for_net(D("50"))


def test_personal_allowance_taper():
    assert personal_allowance(D("50000")) == D("12570")
    assert personal_allowance(D("100000")) == D("12570")
    assert personal_allowance(D("100001")) == D("12570")
    assert personal_allowance(D("100002")) == D("12569")
    assert personal_allowance(D("100005")) == D("12568")
    assert personal_allowance(D("125140")) == D("0")
    assert personal_allowance(D("200000")) == D("0")
    with pytest.raises(ValueError):
        personal_allowance(D("-1"))


def test_taxable_income():
    assert taxable_income(D("50000")) == D("37430")
    assert taxable_income(D("50000"), [D("1000"), D("430")]) == D("36000")
    assert taxable_income(D("10000")) == D("0")
    assert taxable_income(D("110000")) == D("102430")


def test_taxable_income_negative_deduction():
    with pytest.raises(ValueError):
        taxable_income(D("50000"), [D("100"), D("-1")])


def test_schedules_are_independent():
    a = TaxSchedule([(0, 10)])
    b = TaxSchedule([(0, 20)])
    assert a.tax(D("100")) == D("10.00")
    assert b.tax(D("100")) == D("20.00")


def test_single_bracket_schedule():
    flat = TaxSchedule([(0, 25)])
    assert flat.breakdown(D("400")) == [(D("0"), None, D("400"), D("100.00"))]
    assert flat.marginal_rate(D("0")) == D("25")
    assert flat.gross_for_net(D("75")) == 100


def test_taxable_income_with_empty_deductions():
    assert taxable_income(D("100001"), []) == D("87431")
    assert taxable_income(D("100002")) == D("87433")
