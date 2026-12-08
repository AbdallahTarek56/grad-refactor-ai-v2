from datetime import date
from decimal import Decimal

import pytest

from subject import (
    Subscription,
    add_month,
    days_in_period,
    proration_for_change,
    prorate,
    remaining_days,
)

START = date(2026, 4, 1)
END = date(2026, 5, 1)


def D(text):
    return Decimal(text)


def test_add_month_clamps():
    assert add_month(date(2026, 1, 31)) == date(2026, 2, 28)
    assert add_month(date(2028, 1, 31)) == date(2028, 2, 29)
    assert add_month(date(2026, 12, 15)) == date(2027, 1, 15)
    assert add_month(date(2026, 3, 31)) == date(2026, 4, 30)
    assert add_month(date(2026, 4, 30)) == date(2026, 5, 30)


def test_days_in_period():
    assert days_in_period(START, END) == 30
    assert days_in_period(START, date(2026, 4, 2)) == 1
    with pytest.raises(ValueError):
        days_in_period(START, START)
    with pytest.raises(ValueError):
        days_in_period(END, START)


def test_remaining_days_bounds():
    assert remaining_days(START, START, END) == 30
    assert remaining_days(date(2026, 4, 30), START, END) == 1
    assert remaining_days(date(2026, 4, 16), START, END) == 15
    with pytest.raises(ValueError):
        remaining_days(END, START, END)
    with pytest.raises(ValueError):
        remaining_days(date(2026, 3, 31), START, END)


def test_prorate_rounding():
    assert prorate(D("10.00"), 1, 8) == D("1.25")
    assert prorate(D("0.05"), 1, 2) == D("0.03")
    assert prorate(D("10.00"), 20, 30) == D("6.67")
    assert prorate(D("10.00"), 0, 30) == D("0.00")
    assert prorate(D("10.00"), 30, 30) == D("10.00")


def test_prorate_errors():
    with pytest.raises(ValueError):
        prorate(D("10"), 31, 30)
    with pytest.raises(ValueError):
        prorate(D("10"), -1, 30)
    with pytest.raises(ValueError):
        prorate(D("10"), 0, 0)


def test_proration_for_change_upgrade_and_downgrade():
    assert proration_for_change(D("10"), D("30"), START, END, date(2026, 4, 16)) == D("10.00")
    assert proration_for_change(D("10"), D("30"), START, END, date(2026, 4, 11)) == D("13.33")
    assert proration_for_change(D("30"), D("10"), START, END, date(2026, 4, 11)) == D("-13.33")


def test_proration_for_change_edges():
    assert proration_for_change(D("10"), D("30"), START, END, START) == D("20.00")
    assert proration_for_change(D("10"), D("30"), START, END, date(2026, 4, 30)) == D("0.67")
    with pytest.raises(ValueError):
        proration_for_change(D("10"), D("30"), START, END, END)


def test_subscription_init():
    sub = Subscription(" Basic ", START, END)
    assert sub.plan == "basic"
    assert sub.credit == D("0.00")
    assert sub.events == []
    with pytest.raises(KeyError):
        Subscription("gold", START, END)
    with pytest.raises(ValueError):
        Subscription("basic", END, START)


def test_upgrade_charges_and_keeps_credit():
    sub = Subscription("basic", START, END)
    assert sub.change_plan("PRO", date(2026, 4, 16)) == D("10.00")
    assert sub.plan == "pro"
    assert sub.credit == D("0.00")
    assert sub.events == [(date(2026, 4, 16), "change", "pro", D("10.00"))]


def test_downgrade_adds_credit():
    sub = Subscription("pro", START, END)
    assert sub.change_plan("basic", date(2026, 4, 11)) == D("-13.33")
    assert sub.credit == D("13.33")
    sub.change_plan("team", date(2026, 4, 21))
    assert sub.credit == D("13.33")


def test_change_plan_errors():
    sub = Subscription("pro", START, END)
    with pytest.raises(ValueError):
        sub.change_plan(" PRO ", date(2026, 4, 10))
    with pytest.raises(KeyError):
        sub.change_plan("gold", date(2026, 4, 10))
    with pytest.raises(ValueError):
        sub.change_plan("basic", END)
    assert sub.plan == "pro"
    assert sub.events == []


def test_renew_uses_credit_and_carries_rest():
    sub = Subscription("pro", START, END)
    sub.change_plan("basic", date(2026, 4, 11))
    assert sub.renew() == D("0.00")
    assert (sub.period_start, sub.period_end) == (date(2026, 5, 1), date(2026, 6, 1))
    assert sub.credit == D("3.33")
    assert sub.renew() == D("6.67")
    assert sub.credit == D("0.00")
    assert sub.renew() == D("10.00")
    assert sub.period_end == date(2026, 8, 1)


def test_renew_events():
    sub = Subscription("team", START, END)
    sub.renew()
    assert sub.events == [(date(2026, 5, 1), "renew", "team", D("90.00"))]


def test_cancel_refund_without_credit():
    sub = Subscription("pro", START, END)
    assert sub.cancel(date(2026, 4, 21)) == D("10.00")
    assert sub.plan is None
    assert sub.events[-1] == (date(2026, 4, 21), "cancel", "pro", D("10.00"))


def test_cancel_refund_includes_credit():
    sub = Subscription("pro", START, END)
    sub.change_plan("basic", date(2026, 4, 11))
    assert sub.cancel(date(2026, 4, 21)) == D("16.66")
    assert sub.credit == D("0.00")


def test_cancelled_subscription_is_frozen():
    sub = Subscription("pro", START, END)
    sub.cancel(START)
    with pytest.raises(RuntimeError):
        sub.change_plan("basic", START)
    with pytest.raises(RuntimeError):
        sub.renew()
    with pytest.raises(RuntimeError):
        sub.cancel(START)


def test_custom_plans_and_isolation():
    plans = {"Mini": "4.00", "Max": "12.00"}
    a = Subscription("mini", START, END, plans)
    b = Subscription("mini", START, END, plans)
    assert a.change_plan("max", date(2026, 4, 16)) == D("4.00")
    assert b.plan == "mini"
    assert b.events == []
    assert a.plans == {"mini": D("4.00"), "max": D("12.00")}


def test_default_plans_not_mutated():
    sub = Subscription("basic", START, END)
    sub.plans["basic"] = D("99")
    assert Subscription("basic", START, END).plans["basic"] == D("10.00")
