from datetime import datetime, timedelta

import pytest

from subject import CreditAccount, CreditDeclined, Hold, hold_number

T0 = datetime(2026, 12, 1, 9, 0, 0)
WEEK = timedelta(days=7)
SECOND = timedelta(seconds=1)


@pytest.fixture
def acct():
    a = CreditAccount("acc-1", 100000, buffer_percent=10)
    a.authorize(60000, T0)
    return a


def test_hold_expiry_is_exclusive():
    hold = Hold("H1", 100, T0)
    assert hold.expires() == T0 + WEEK
    assert hold.is_active(T0 + WEEK - SECOND) is True
    assert hold.is_active(T0 + WEEK) is False


def test_hold_number():
    assert hold_number("H12") == 12
    for bad in ("12", "H", "Hx", "h3"):
        with pytest.raises(ValueError):
            hold_number(bad)


def test_constructor_validation():
    with pytest.raises(ValueError):
        CreditAccount("a", -1)
    with pytest.raises(ValueError):
        CreditAccount("a", 100, -1)
    acct = CreditAccount("a", 0)
    assert acct.available(T0) == 0


def test_authorize_reduces_available(acct):
    assert acct.held_amount(T0) == 60000
    assert acct.available(T0) == 40000
    assert list(acct.holds) == ["H1"]


def test_authorize_up_to_buffer_inclusive(acct):
    assert acct.authorize(50000, T0) == "H2"
    assert acct.available(T0) == -10000
    with pytest.raises(CreditDeclined):
        acct.authorize(1, T0)


def test_authorize_without_buffer():
    acct = CreditAccount("a", 100000)
    with pytest.raises(CreditDeclined):
        acct.authorize(100001, T0)
    assert acct.authorize(100000, T0) == "H1"
    with pytest.raises(CreditDeclined):
        acct.authorize(1, T0)


def test_buffer_rounds_down():
    acct = CreditAccount("a", 999, buffer_percent=10)
    assert acct.authorize(1098, T0) == "H1"
    acct2 = CreditAccount("b", 999, buffer_percent=10)
    with pytest.raises(CreditDeclined):
        acct2.authorize(1099, T0)


def test_declined_does_not_use_an_id():
    acct = CreditAccount("a", 100)
    with pytest.raises(CreditDeclined):
        acct.authorize(101, T0)
    assert acct.authorize(10, T0) == "H1"
    assert acct.authorize(10, T0) == "H2"


def test_authorize_rejects_non_positive(acct):
    with pytest.raises(ValueError):
        acct.authorize(0, T0)
    assert len(acct.holds) == 1


def test_expired_holds_free_credit(acct):
    assert acct.available(T0 + WEEK - SECOND) == 40000
    assert acct.available(T0 + WEEK) == 100000
    assert acct.authorize(110000, T0 + WEEK) == "H2"


def test_capture_posts_and_removes_hold(acct):
    acct.authorize(50000, T0)
    assert acct.capture("H1", 59000, T0 + timedelta(days=1)) == 59000
    assert "H1" not in acct.holds
    assert acct.available(T0) == -9000


def test_capture_amount_bounds(acct):
    with pytest.raises(ValueError):
        acct.capture("H1", 60001, T0)
    with pytest.raises(ValueError):
        acct.capture("H1", 0, T0)
    assert acct.balance == 0
    assert acct.capture("H1", 60000, T0) == 60000


def test_capture_expired_or_unknown(acct):
    with pytest.raises(KeyError):
        acct.capture("H1", 100, T0 + WEEK)
    with pytest.raises(KeyError):
        acct.capture("H9", 100, T0)
    assert acct.capture("H1", 100, T0 + WEEK - SECOND) == 100


def test_release(acct):
    assert acct.release("H1") == 60000
    assert acct.available(T0) == 100000
    with pytest.raises(KeyError):
        acct.release("H1")


def test_expire_holds_in_issue_order():
    acct = CreditAccount("a", 10000)
    for _ in range(11):
        acct.authorize(10, T0)
    acct.authorize(10, T0 + timedelta(days=2))
    expired = acct.expire_holds(T0 + WEEK)
    assert expired == [f"H{n}" for n in range(1, 12)]
    assert list(acct.holds) == ["H12"]
    assert acct.expire_holds(T0 + WEEK) == []


def test_pay(acct):
    acct.capture("H1", 59000, T0)
    assert acct.pay(70000) == -11000
    assert acct.available(T0) == 111000
    with pytest.raises(ValueError):
        acct.pay(0)


def test_utilization(acct):
    acct.authorize(49000, T0)
    acct.capture("H1", 60000, T0)
    assert acct.utilization_percent(T0) == 109
    small = CreditAccount("s", 30000)
    small.authorize(10000, T0)
    assert small.utilization_percent(T0) == 33
    small.pay(20000)
    assert small.utilization_percent(T0) == 0


def test_utilization_zero_limit():
    acct = CreditAccount("z", 0)
    assert acct.utilization_percent(T0) == 0
    acct.balance = 5
    assert acct.utilization_percent(T0) == 100


def test_accounts_do_not_share_holds():
    a = CreditAccount("a", 100)
    b = CreditAccount("b", 100)
    a.authorize(50, T0)
    assert b.holds == {}
    assert b.authorize(100, T0) == "H1"
