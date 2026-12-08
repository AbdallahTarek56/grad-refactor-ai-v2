from datetime import date

import pytest

from subject import (
    WateringLog,
    Zone,
    deficit_mm,
    effective_rain,
    liters_for,
    minutes_for,
    normalize_soil,
    plan_week,
    rainfall_in_window,
    should_skip,
)

TODAY = date(2026, 6, 10)


def zones():
    return [
        Zone("lawn", 40, "Loam ", 20, 20),
        Zone("bed", 10, "sand", 25, 5),
        Zone("pots", 2, "clay", 10, 2),
    ]


def test_normalize_soil():
    assert normalize_soil("  CLAY ") == "clay"
    with pytest.raises(ValueError):
        normalize_soil("peat")


def test_rainfall_window_inclusive_edges():
    readings = {date(2026, 6, 3): 4.0, date(2026, 6, 4): 1.5, date(2026, 6, 10): 2.25}
    assert rainfall_in_window(readings, TODAY, 7) == 3.75
    assert rainfall_in_window(readings, TODAY, 8) == 7.75
    assert rainfall_in_window(readings, TODAY, 1) == 2.25


def test_rainfall_window_empty_and_bad_days():
    assert rainfall_in_window({}, TODAY, 3) == 0.0
    with pytest.raises(ValueError):
        rainfall_in_window({}, TODAY, 0)


def test_rainfall_window_negative_only_inside():
    readings = {date(2026, 6, 1): -1.0, date(2026, 6, 10): 1.0}
    assert rainfall_in_window(readings, TODAY, 2) == 1.0
    with pytest.raises(ValueError):
        rainfall_in_window(readings, TODAY, 10)


def test_effective_rain_lower_limit():
    assert effective_rain(1.99) == 0.0
    assert effective_rain(2.0) == 1.6
    assert effective_rain(0) == 0.0


def test_effective_rain_upper_cap():
    assert effective_rain(10) == 8.0
    assert effective_rain(25) == 20.0
    assert effective_rain(30) == 20.0
    assert effective_rain(3.33) == 2.66


def test_deficit_uses_soil_factor():
    lawn, bed, pots = zones()
    assert deficit_mm(bed, 0) == 32.5
    assert deficit_mm(pots, 0) == 8.0
    assert deficit_mm(lawn, 5) == 15.0


def test_deficit_subtracts_irrigation_rounds_and_floors():
    z = Zone("x", 1, "loam", 10, 1)
    assert deficit_mm(z, 3.33, 1.0) == 5.7
    assert deficit_mm(z, 6, 4) == 0.0
    assert deficit_mm(z, 8, 4) == 0.0


def test_liters_for():
    assert liters_for(Zone("x", 12.5, "loam", 10, 1), 3) == 37.5
    assert liters_for(Zone("x", 3, "loam", 10, 1), 0.33) == 1.0


def test_minutes_for_rounds_up_only_when_needed():
    assert minutes_for(Zone("x", 3, "loam", 10, 4), 2) == 2
    assert minutes_for(Zone("x", 10, "loam", 10, 5), 2) == 4
    assert minutes_for(Zone("x", 10, "loam", 10, 5), 0) == 0


def test_minutes_for_bad_flow():
    with pytest.raises(ValueError):
        minutes_for(Zone("x", 3, "loam", 10, 0), 2)
    with pytest.raises(ValueError):
        minutes_for(Zone("x", 3, "loam", 10, -1), 2)


def test_should_skip_threshold_inclusive():
    assert should_skip({date(2026, 6, 9): 3, date(2026, 6, 10): 3}, TODAY) is True
    assert should_skip({date(2026, 6, 9): 3, date(2026, 6, 10): 2.9}, TODAY) is False
    assert should_skip({date(2026, 6, 8): 10}, TODAY) is False
    assert should_skip({date(2026, 6, 10): 4}, TODAY, threshold=4) is True


def test_plan_week_orders_by_minutes_desc():
    readings = {date(2026, 6, 4): 10}
    # stored 8.0: bed 24.5 mm -> 245 L / 5 = 49 min; lawn 12 mm -> 480 L / 20 = 24; pots 0
    assert plan_week(zones(), readings, TODAY) == [("bed", 49), ("lawn", 24)]


def test_plan_week_cap_and_name_tiebreak():
    readings = {date(2026, 6, 4): 10}
    assert plan_week(zones(), readings, TODAY, max_minutes=30) == [("bed", 30), ("lawn", 24)]
    assert plan_week(zones(), readings, TODAY, max_minutes=20) == [("bed", 20), ("lawn", 20)]


def test_plan_week_window_is_seven_days():
    outside = {date(2026, 6, 3): 10}
    # rain 7 days back is outside the window, so nothing is subtracted
    assert plan_week(zones(), outside, TODAY, max_minutes=1000) == [
        ("bed", 65),
        ("lawn", 40),
        ("pots", 8),
    ]


def test_plan_week_effective_rain_per_day():
    readings = {date(2026, 6, 5): 1.5, date(2026, 6, 6): 30}
    # 1.5 mm counts 0 and 30 mm counts 20 -> lawn 0, pots 0, bed 12.5 mm -> 25 min
    assert plan_week(zones(), readings, TODAY) == [("bed", 25)]


def test_plan_week_skips_after_rain_and_empty():
    assert plan_week(zones(), {date(2026, 6, 10): 6}, TODAY) == []
    assert plan_week([], {}, TODAY) == []


def test_log_record_returns_running_total():
    log = WateringLog()
    assert log.record("bed", date(2026, 6, 1), 10) == 10
    assert log.record("bed", date(2026, 6, 3), 15) == 25
    assert log.record("lawn", date(2026, 6, 3), 5) == 5


def test_log_record_rejects_non_positive():
    log = WateringLog()
    with pytest.raises(ValueError):
        log.record("bed", TODAY, 0)
    assert log.last_watered("bed") is None


def test_log_minutes_between_inclusive():
    log = WateringLog()
    log.record("bed", date(2026, 6, 1), 10)
    log.record("bed", date(2026, 6, 3), 15)
    log.record("bed", date(2026, 6, 5), 7)
    assert log.minutes_between("bed", date(2026, 6, 1), date(2026, 6, 3)) == 25
    assert log.minutes_between("bed", date(2026, 6, 2), date(2026, 6, 4)) == 15
    assert log.minutes_between("bed", date(2026, 6, 3), date(2026, 6, 5)) == 22
    assert log.minutes_between("lawn", date(2026, 6, 1), date(2026, 6, 9)) == 0


def test_log_last_watered_is_latest_not_last_recorded():
    log = WateringLog()
    log.record("bed", date(2026, 6, 5), 10)
    log.record("bed", date(2026, 6, 2), 10)
    assert log.last_watered("bed") == date(2026, 6, 5)


def test_logs_do_not_share_state():
    a, b = WateringLog(), WateringLog()
    a.record("bed", TODAY, 5)
    assert b.runs == {}
