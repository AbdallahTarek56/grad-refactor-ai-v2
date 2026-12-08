from datetime import date, timedelta

import pytest

from subject import RewardsAccount, base_points, leaderboard, normalize_material, tier_for

D = date(2026, 1, 10)


def day(n):
    return D + timedelta(days=n)


def busy_account():
    acc = RewardsAccount("Nour")
    acc.drop_off("plastic", 20, D)
    acc.drop_off("metal", 10, D)
    acc.drop_off("metal", 20, day(1))
    acc.drop_off("plastic", 10, day(2))
    return acc


def test_normalize_material():
    assert normalize_material(" PET ") == "plastic"
    assert normalize_material("Cardboard") == "paper"
    assert normalize_material("glass") == "glass"
    with pytest.raises(ValueError):
        normalize_material("wood")


def test_base_points_floor():
    assert base_points("plastic", 2.55) == 25
    assert base_points("paper", 2.5) == 10
    assert base_points("paper", 0.1) == 0
    assert base_points("cans", 3) == 45


def test_base_points_kg_limits():
    assert base_points("metal", 50) == 750
    for kg in (50.01, 0, -1):
        with pytest.raises(ValueError):
            base_points("metal", kg)


def test_tier_thresholds_inclusive():
    assert tier_for(0) == ("bronze", 1.0)
    assert tier_for(499) == ("bronze", 1.0)
    assert tier_for(500) == ("silver", 1.1)
    assert tier_for(1999) == ("silver", 1.1)
    assert tier_for(2000) == ("gold", 1.25)


def test_drop_off_awards_and_updates_totals():
    acc = RewardsAccount("Nour")
    assert acc.drop_off("plastic", 20, D) == 200
    assert acc.lifetime_points == 200
    assert acc.lots == [[D, 200]]
    assert acc.daily_awarded == {D: 200}


def test_daily_cap_limits_and_blocks():
    acc = RewardsAccount("Nour")
    acc.drop_off("plastic", 20, D)
    assert acc.drop_off("metal", 10, D) == 100
    assert acc.drop_off("glass", 5, D) == 0
    assert len(acc.lots) == 2
    assert acc.daily_awarded[D] == 300
    assert acc.drop_off("glass", 5, day(1)) == 30


def test_daily_cap_exact_fit():
    acc = RewardsAccount("Nour")
    assert acc.drop_off("metal", 20, D) == 300
    assert acc.lifetime_points == 300


def test_multiplier_uses_tier_before_drop():
    acc = busy_account()
    assert acc.lifetime_points == 710
    assert acc.lots[-1] == [day(2), 110]


def test_gold_multiplier():
    acc = RewardsAccount("Sam", lifetime_points=2000)
    assert acc.drop_off("glass", 7, D) == 52
    assert acc.lifetime_points == 2052


def test_zero_point_drop_adds_no_lot():
    acc = RewardsAccount("Nour")
    assert acc.drop_off("paper", 0.1, D) == 0
    assert acc.lots == []
    assert acc.daily_awarded == {}


def test_balance_and_expiry_day():
    acc = busy_account()
    assert acc.balance(day(2)) == 710
    assert acc.balance(day(364)) == 710
    assert acc.balance(day(365)) == 410
    assert acc.balance(day(367)) == 0


def test_redeem_oldest_first():
    acc = busy_account()
    assert acc.redeem(250, day(2)) == 460
    assert acc.lots[0] == [D, 0]
    assert acc.lots[1] == [D, 50]
    assert acc.lifetime_points == 710
    assert acc.balance(day(365)) == 410


def test_redeem_uses_date_order_not_insert_order():
    acc = RewardsAccount("Lee")
    acc.drop_off("metal", 10, day(5))
    acc.drop_off("plastic", 10, D)
    acc.redeem(120, day(6))
    assert acc.lots == [[day(5), 130], [D, 0]]


def test_redeem_errors_change_nothing():
    acc = busy_account()
    with pytest.raises(ValueError):
        acc.redeem(711, day(2))
    with pytest.raises(ValueError):
        acc.redeem(0, day(2))
    assert acc.balance(day(2)) == 710
    assert acc.redeem(710, day(2)) == 0


def test_redeem_ignores_expired_lots():
    acc = busy_account()
    with pytest.raises(ValueError):
        acc.redeem(411, day(365))
    assert acc.redeem(410, day(365)) == 0


def test_expiring_within_inclusive_limit():
    acc = busy_account()
    assert acc.expiring_within(day(300), 65) == 300
    assert acc.expiring_within(day(300), 66) == 600
    assert acc.expiring_within(day(300), 64) == 0
    assert acc.expiring_within(day(365), 1) == 300


def test_leaderboard_order_and_ties():
    a = RewardsAccount("Zara", lifetime_points=500)
    b = RewardsAccount("Adam", lifetime_points=500)
    c = RewardsAccount("Mia", lifetime_points=900)
    d = RewardsAccount("Bo", lifetime_points=10)
    assert leaderboard([a, b, c, d]) == [("Mia", 900), ("Adam", 500), ("Zara", 500)]
    assert leaderboard([a, b, c, d], top=1) == [("Mia", 900)]
    assert leaderboard([]) == []


def test_accounts_do_not_share_lots():
    a, b = RewardsAccount("A"), RewardsAccount("B")
    a.drop_off("plastic", 1, D)
    assert b.lots == []
    assert b.daily_awarded == {}
