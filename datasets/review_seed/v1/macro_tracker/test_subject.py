from datetime import date

import pytest

from subject import Food, Tracker, food_key, macro_kcal, macro_split, scale

OATS = Food("Rolled  Oats", 380, 13, 67, 7)
EGG = Food("Egg", 155, 13, 1.1, 11)
RICE = Food("White Rice", 130, 2.7, 28, 0.3)
BAR = Food("Bar", 100, 0, 0, 0)
D1 = date(2026, 3, 2)
D2 = date(2026, 3, 3)
D3 = date(2026, 3, 4)


def tracker():
    return Tracker(2000, [OATS, EGG, RICE, BAR])


def test_food_key_normalizes():
    assert food_key("  Rolled   OATS ") == "rolled oats"
    assert food_key("egg") == "egg"


def test_scale_values():
    assert scale(OATS, 50) == {"kcal": 190.0, "protein": 6.5, "carbs": 33.5, "fat": 3.5}
    assert scale(EGG, 120) == {"kcal": 186.0, "protein": 15.6, "carbs": 1.3, "fat": 13.2}


def test_scale_rejects_non_positive():
    with pytest.raises(ValueError):
        scale(OATS, 0)
    with pytest.raises(ValueError):
        scale(OATS, -5)
    assert scale(OATS, 0.1)["kcal"] == 0.4


def test_macro_kcal_weights():
    assert macro_kcal(10, 20, 5) == 165
    assert macro_kcal(5, 20, 10) == 190
    assert macro_kcal(0, 0, 0) == 0


def test_macro_split_percent():
    assert macro_split(10, 20, 5) == {"protein": 24, "carbs": 48, "fat": 27}
    assert macro_split(0, 0, 1) == {"protein": 0, "carbs": 0, "fat": 100}


def test_macro_split_zero_and_negative():
    assert macro_split(0, 0, 0) == {"protein": 0, "carbs": 0, "fat": 0}
    with pytest.raises(ValueError):
        macro_split(1, -1, 1)


def test_tracker_requires_positive_target():
    with pytest.raises(ValueError):
        Tracker(0)


def test_add_food_duplicate_by_key():
    t = Tracker(1800)
    assert t.add_food(Food("Greek Yogurt", 59, 10, 3.6, 0.4)) == "greek yogurt"
    with pytest.raises(ValueError):
        t.add_food(Food(" greek  YOGURT", 60, 10, 3.6, 0.4))


def test_log_matches_normalized_name():
    t = tracker()
    assert t.log(D1, "white RICE", 300) == {"kcal": 390.0, "protein": 8.1, "carbs": 84.0, "fat": 0.9}


def test_log_unknown_or_bad_grams_logs_nothing():
    t = tracker()
    with pytest.raises(KeyError):
        t.log(D1, "pizza", 100)
    with pytest.raises(ValueError):
        t.log(D1, "egg", 0)
    assert t.totals(D1) == {"kcal": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0}


def test_totals_sum_entries():
    t = tracker()
    t.log(D1, "rolled oats", 100)
    t.log(D1, "egg", 120)
    t.log(D1, "white rice", 300)
    t.log(D1, "egg", 60)
    assert t.totals(D1) == {"kcal": 1049.0, "protein": 44.5, "carbs": 153.0, "fat": 27.7}
    assert t.totals(D2)["kcal"] == 0.0


def test_remaining_positive_and_negative():
    t = tracker()
    t.log(D1, "rolled oats", 100)
    assert t.remaining(D1) == 1620.0
    t.log(D2, "bar", 2150)
    assert t.remaining(D2) == -150.0
    assert t.remaining(D3) == 2000.0


def test_over_target_strictly_above_limit():
    t = tracker()
    t.log(D1, "bar", 2100)
    t.log(D2, "bar", 2101)
    assert t.over_target_days(D1, D3) == [D2]


def test_over_target_custom_tolerance_and_order():
    t = tracker()
    t.log(D3, "bar", 2001)
    t.log(D1, "bar", 2000)
    t.log(D2, "bar", 2500)
    assert t.over_target_days(D1, D3, tolerance_pct=0) == [D2, D3]
    assert t.over_target_days(D1, D3, tolerance_pct=25) == []


def test_over_target_range_inclusive_and_invalid():
    t = tracker()
    t.log(D1, "bar", 3000)
    t.log(D3, "bar", 3000)
    assert t.over_target_days(D1, D1) == [D1]
    assert t.over_target_days(D2, D3) == [D3]
    with pytest.raises(ValueError):
        t.over_target_days(D3, D1)


def test_top_foods_merges_and_orders():
    t = tracker()
    t.log(D1, "rolled oats", 100)
    t.log(D1, "egg", 120)
    t.log(D1, "white rice", 300)
    t.log(D1, "egg", 60)
    assert t.top_foods(D1) == [("white rice", 390.0), ("rolled oats", 380.0), ("egg", 279.0)]
    assert t.top_foods(D1, 2) == [("white rice", 390.0), ("rolled oats", 380.0)]


def test_top_foods_tie_by_name_and_empty():
    t = Tracker(2000, [Food("Zucchini", 100, 1, 1, 1), Food("Apple", 50, 0, 13, 0)])
    t.log(D1, "zucchini", 100)
    t.log(D1, "apple", 200)
    assert t.top_foods(D1) == [("apple", 100.0), ("zucchini", 100.0)]
    assert t.top_foods(D1, 0) == []
    assert t.top_foods(D2) == []


def test_trackers_do_not_share_state():
    a = tracker()
    b = tracker()
    a.log(D1, "egg", 100)
    assert b.totals(D1)["kcal"] == 0.0
    a.add_food(Food("Milk", 64, 3.4, 4.8, 3.6))
    assert "milk" not in b.catalog
