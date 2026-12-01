from datetime import date
from decimal import Decimal

import pytest

from subject import (
    Invoice,
    LateFeePolicy,
    assess,
    days_late,
    fee_schedule,
    is_within_grace,
    late_fee,
    started_months,
    total_fees,
)

DUE = date(2026, 11, 1)
TODAY = date(2026, 12, 2)
POLICY = LateFeePolicy()


def D(text):
    return Decimal(text)


@pytest.fixture
def invoices():
    return [
        Invoice("i1", "ACME", D("1000"), date(2026, 11, 1)),
        Invoice("i2", " acme ", D("500"), date(2026, 11, 15)),
        Invoice("i3", "Bolt", D("200"), date(2026, 11, 28)),
        Invoice("i4", "Bolt", D("2000"), date(2026, 10, 1)),
    ]


def test_policy_validation():
    with pytest.raises(ValueError):
        LateFeePolicy(grace_days=-1)
    with pytest.raises(ValueError):
        LateFeePolicy(flat_fee=D("-1"))
    with pytest.raises(ValueError):
        LateFeePolicy(cap_percent=D("-0.1"))
    assert LateFeePolicy(grace_days=0).grace_days == 0


def test_days_late():
    assert days_late(DUE, date(2026, 10, 30)) == 0
    assert days_late(DUE, DUE) == 0
    assert days_late(DUE, date(2026, 11, 2)) == 1
    assert days_late(DUE, TODAY) == 31


def test_grace_boundary():
    assert is_within_grace(DUE, date(2026, 11, 6), POLICY) is True
    assert is_within_grace(DUE, date(2026, 11, 7), POLICY) is False
    assert is_within_grace(DUE, date(2026, 11, 2), LateFeePolicy(grace_days=0)) is False


def test_started_months():
    assert started_months(0) == 0
    assert started_months(1) == 1
    assert started_months(30) == 1
    assert started_months(31) == 2
    assert started_months(60) == 2
    assert started_months(61) == 3
    with pytest.raises(ValueError):
        started_months(-1)


def test_fee_within_and_after_grace():
    assert late_fee(D("1000"), DUE, date(2026, 11, 6), POLICY) == D("0.00")
    assert late_fee(D("1000"), DUE, date(2026, 11, 7), POLICY) == D("40.00")


def test_fee_month_boundaries():
    assert late_fee(D("1000"), DUE, date(2026, 12, 1), POLICY) == D("40.00")
    assert late_fee(D("1000"), DUE, date(2026, 12, 2), POLICY) == D("55.00")


def test_fee_cap():
    assert late_fee(D("1000"), DUE, date(2027, 5, 1), POLICY) == D("100.00")
    assert late_fee(D("2000"), date(2026, 10, 1), TODAY, POLICY) == D("115.00")


def test_min_balance_boundary():
    assert late_fee(D("9.99"), DUE, TODAY, POLICY) == D("0.00")
    assert late_fee(D("10.00"), DUE, TODAY, POLICY) == D("1.00")


def test_fee_rounding():
    assert late_fee(D("333.33"), DUE, date(2026, 11, 20), POLICY) == D("30.00")
    policy = LateFeePolicy(flat_fee=D("0"), monthly_percent=D("1"), cap_percent=D("100"))
    assert late_fee(D("0.50"), DUE, date(2026, 11, 20), LateFeePolicy(min_balance=D("0"), flat_fee=D("0"), monthly_percent=D("1"))) == D("0.01")
    assert late_fee(D("12.34"), DUE, date(2026, 11, 20), policy) == D("0.12")


def test_fee_rejects_non_positive_amount():
    with pytest.raises(ValueError):
        late_fee(D("0"), DUE, TODAY, POLICY)


def test_custom_policy_argument_order():
    policy = LateFeePolicy(grace_days=10, flat_fee=D("5"), monthly_percent=D("2"), cap_percent=D("50"))
    assert late_fee(D("100"), DUE, date(2026, 11, 11), policy) == D("0.00")
    assert late_fee(D("100"), DUE, date(2026, 11, 12), policy) == D("7.00")
    assert late_fee(D("100"), date(2026, 11, 12), DUE, policy) == D("0.00")


def test_assess_without_waivers(invoices):
    assert assess(invoices, TODAY, POLICY) == [("i4", D("115.00")), ("i1", D("55.00")), ("i2", D("32.50"))]


def test_assess_waives_earliest_due_for_first_timer(invoices):
    assert assess(invoices, TODAY, POLICY, {"ACME"}) == [("i4", D("115.00")), ("i2", D("32.50"))]
    assert assess(invoices, TODAY, POLICY, {" bolt "}) == [("i1", D("55.00")), ("i2", D("32.50"))]


def test_assess_waiver_tie_uses_smallest_id():
    invs = [
        Invoice("b2", "Zed", D("100"), DUE),
        Invoice("b1", "Zed", D("100"), DUE),
    ]
    assert assess(invs, TODAY, POLICY, {"zed"}) == [("b2", D("10.00"))]


def test_assess_ties_sorted_by_id_and_empty():
    invs = [Invoice("z", "A", D("100"), DUE), Invoice("a", "B", D("100"), DUE)]
    assert assess(invs, TODAY, POLICY) == [("a", D("10.00")), ("z", D("10.00"))]
    assert assess([], TODAY, POLICY) == []


def test_assess_waiver_for_customer_without_fees(invoices):
    assert assess(invoices, TODAY, POLICY, {"Nobody"}) == assess(invoices, TODAY, POLICY)


def test_total_fees(invoices):
    assert total_fees(assess(invoices, TODAY, POLICY)) == D("202.50")
    assert total_fees([]) == D("0.00")


def test_fee_schedule():
    checkpoints = [date(2026, 11, 6), date(2026, 11, 7), date(2026, 12, 2), date(2027, 5, 1)]
    assert fee_schedule(D("1000"), DUE, checkpoints, POLICY) == [D("0.00"), D("40.00"), D("55.00"), D("100.00")]
    assert fee_schedule(D("1000"), DUE, [], POLICY) == []
