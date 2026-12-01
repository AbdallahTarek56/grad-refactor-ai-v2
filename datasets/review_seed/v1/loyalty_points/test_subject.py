from datetime import date
from decimal import Decimal

import pytest

from subject import LoyaltyAccount, PointBatch, base_points, multiplier_for, tier_for


def D(text):
    return Decimal(text)


def test_tier_thresholds_inclusive():
    assert tier_for(0) == "BRONZE"
    assert tier_for(999) == "BRONZE"
    assert tier_for(1000) == "SILVER"
    assert tier_for(4999) == "SILVER"
    assert tier_for(5000) == "GOLD"
    with pytest.raises(ValueError):
        tier_for(-1)


def test_multiplier_for():
    assert multiplier_for("silver") == D("1.5")
    assert multiplier_for(" Gold ") == D("2.0")
    assert multiplier_for("BRONZE") == D("1.0")
    with pytest.raises(ValueError):
        multiplier_for("platinum")


def test_base_points_drops_fraction():
    assert base_points(D("99.99")) == 99
    assert base_points(D("0")) == 0
    assert base_points(D("100")) == 100
    with pytest.raises(ValueError):
        base_points(D("-0.01"))


def test_batch_expiry_day_is_exclusive():
    batch = PointBatch(date(2026, 1, 1), 10, 10)
    assert batch.expires_on() == date(2027, 1, 1)
    assert batch.is_live(date(2026, 12, 31)) is True
    assert batch.is_live(date(2027, 1, 1)) is False


def test_earn_uses_tier_before_purchase():
    acct = LoyaltyAccount("m1")
    assert acct.earn(D("999.99"), date(2026, 1, 10)) == 999
    assert acct.tier(date(2026, 1, 10)) == "BRONZE"
    assert acct.earn(D("1"), date(2026, 1, 11)) == 1
    assert acct.tier(date(2026, 1, 11)) == "SILVER"
    assert acct.earn(D("101"), date(2026, 1, 12)) == 151
    assert [b.points for b in acct.batches] == [999, 1, 151]


def test_gold_multiplier():
    acct = LoyaltyAccount("m1")
    acct.earn(D("5000"), date(2026, 3, 1))
    assert acct.earn(D("10"), date(2026, 3, 2)) == 20


def test_earn_zero_points_adds_no_batch():
    acct = LoyaltyAccount("m1")
    assert acct.earn(D("0.99"), date(2026, 1, 1)) == 0
    assert acct.batches == []


def test_earn_date_order():
    acct = LoyaltyAccount("m1")
    acct.earn(D("10"), date(2026, 1, 12))
    acct.earn(D("10"), date(2026, 1, 12))
    with pytest.raises(ValueError):
        acct.earn(D("10"), date(2026, 1, 11))
    assert len(acct.batches) == 2


def test_tier_window_bounds():
    acct = LoyaltyAccount("m1")
    acct.earn(D("1000"), date(2026, 1, 1))
    assert acct.points_in_window(date(2026, 12, 31)) == 1000
    assert acct.points_in_window(date(2027, 1, 1)) == 0
    assert acct.points_in_window(date(2025, 12, 31)) == 0
    assert acct.tier(date(2026, 12, 31)) == "SILVER"
    assert acct.tier(date(2027, 1, 1)) == "BRONZE"


def test_balance_respects_expiry():
    acct = LoyaltyAccount("m1")
    acct.earn(D("1000"), date(2026, 1, 1))
    acct.earn(D("100"), date(2026, 6, 1))
    assert acct.balance(date(2026, 12, 31)) == 1150
    assert acct.balance(date(2027, 1, 1)) == 150


def test_expire_counts_once():
    acct = LoyaltyAccount("m1")
    acct.earn(D("1000"), date(2026, 1, 1))
    assert acct.expire(date(2026, 12, 31)) == 0
    assert acct.expire(date(2027, 1, 1)) == 1000
    assert acct.expire(date(2027, 1, 2)) == 0
    assert acct.expired_total == 1000
    assert acct.batches[0].remaining == 0


def test_redeem_oldest_first():
    acct = LoyaltyAccount("m1")
    acct.earn(D("100"), date(2026, 1, 1))
    acct.earn(D("200"), date(2026, 2, 1))
    taken = acct.redeem(150, date(2026, 3, 1))
    assert taken == [(date(2026, 1, 1), 100), (date(2026, 2, 1), 50)]
    assert [b.remaining for b in acct.batches] == [0, 150]
    assert acct.redeemed_total == 150
    assert acct.balance(date(2026, 3, 1)) == 150


def test_redeem_whole_balance_and_one_more():
    acct = LoyaltyAccount("m1")
    acct.earn(D("100"), date(2026, 1, 1))
    with pytest.raises(ValueError):
        acct.redeem(101, date(2026, 2, 1))
    assert acct.batches[0].remaining == 100
    assert acct.redeemed_total == 0
    assert acct.redeem(100, date(2026, 2, 1)) == [(date(2026, 1, 1), 100)]
    assert acct.balance(date(2026, 2, 1)) == 0


def test_redeem_rejects_non_positive():
    acct = LoyaltyAccount("m1")
    acct.earn(D("100"), date(2026, 1, 1))
    with pytest.raises(ValueError):
        acct.redeem(0, date(2026, 2, 1))
    with pytest.raises(ValueError):
        acct.redeem(-5, date(2026, 2, 1))


def test_redeem_skips_expired_batches():
    acct = LoyaltyAccount("m1")
    acct.earn(D("100"), date(2026, 1, 1))
    acct.earn(D("200"), date(2026, 6, 1))
    assert acct.redeem(150, date(2027, 1, 1)) == [(date(2026, 6, 1), 150)]
    assert acct.expired_total == 100
    assert acct.redeemed_total == 150
    with pytest.raises(ValueError):
        acct.redeem(51, date(2027, 1, 1))


def test_expiring_within_bounds():
    acct = LoyaltyAccount("m1")
    acct.earn(D("100"), date(2026, 1, 1))
    acct.earn(D("200"), date(2026, 6, 1))
    assert acct.expiring_within(date(2026, 12, 1), 31) == 100
    assert acct.expiring_within(date(2026, 12, 1), 30) == 0
    assert acct.expiring_within(date(2027, 1, 1), 200) == 200
    assert acct.expiring_within(date(2026, 12, 1), 0) == 0
    with pytest.raises(ValueError):
        acct.expiring_within(date(2026, 12, 1), -1)


def test_accounts_do_not_share_batches():
    a = LoyaltyAccount("a")
    b = LoyaltyAccount("b")
    a.earn(D("50"), date(2026, 1, 1))
    assert b.batches == []
    assert b.balance(date(2026, 1, 1)) == 0
    assert a.member_id == "a"


def test_empty_account():
    acct = LoyaltyAccount("m1")
    assert acct.balance(date(2026, 1, 1)) == 0
    assert acct.tier(date(2026, 1, 1)) == "BRONZE"
    assert acct.expire(date(2030, 1, 1)) == 0
    with pytest.raises(ValueError):
        acct.redeem(1, date(2026, 1, 1))
