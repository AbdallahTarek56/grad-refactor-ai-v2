from datetime import datetime, timedelta

import pytest

from subject import AlarmRule, GreenhouseMonitor, dew_point, normalize_sensor

T0 = datetime(2026, 7, 1, 12, 0)


def t(minutes):
    return T0 + timedelta(minutes=minutes)


def monitor():
    return GreenhouseMonitor(
        [
            AlarmRule("Air Temp", low=10, high=30, hysteresis=2),
            AlarmRule("co2", high=1200, hysteresis=100),
        ]
    )


def test_normalize_sensor():
    assert normalize_sensor("  Soil - Moisture ") == "soil_moisture"
    assert normalize_sensor("AIR--temp") == "air_temp"
    with pytest.raises(ValueError):
        normalize_sensor("  - ")


def test_dew_point():
    assert dew_point(20, 50) == 9.3
    assert dew_point(25, 100) == 25.0
    assert dew_point(30, 80) == 26.2


def test_dew_point_humidity_bounds():
    with pytest.raises(ValueError):
        dew_point(20, 0)
    with pytest.raises(ValueError):
        dew_point(20, 100.1)
    assert dew_point(10, 0.5) == -50.4


def test_add_rule_returns_normalized_key():
    m = GreenhouseMonitor()
    assert m.add_rule(AlarmRule(" Soil Moisture", low=20)) == "soil_moisture"
    assert list(m.rules) == ["soil_moisture"]


def test_add_rule_validation():
    m = monitor()
    bad_rules = [
        AlarmRule("a", low=1, high=5, hysteresis=-0.1),
        AlarmRule("b"),
        AlarmRule("c", low=5, high=5),
        AlarmRule("d", low=6, high=5),
        AlarmRule("air  temp", high=40),
    ]
    for rule in bad_rules:
        with pytest.raises(ValueError):
            m.add_rule(rule)
    assert sorted(m.rules) == ["air_temp", "co2"]


def test_high_raise_at_limit_inclusive():
    m = monitor()
    assert m.feed("air temp", 29.9, t(0)) == []
    assert m.feed("air temp", 30, t(1)) == ["RAISE high air_temp"]
    assert m.feed("air temp", 31, t(2)) == []


def test_high_clear_needs_strictly_below_band():
    m = monitor()
    m.feed("air temp", 30, t(0))
    assert m.feed("air temp", 28, t(1)) == []
    assert m.active() == [("air_temp", "high")]
    assert m.feed("air temp", 27.9, t(2)) == ["CLEAR high air_temp"]
    assert m.active() == []


def test_low_raise_and_clear_band():
    m = monitor()
    assert m.feed("air temp", 10.1, t(0)) == []
    assert m.feed("air temp", 10, t(1)) == ["RAISE low air_temp"]
    assert m.feed("air temp", 12, t(2)) == []
    assert m.feed("air temp", 12.1, t(3)) == ["CLEAR low air_temp"]


def test_jump_from_high_to_low_clears_first():
    m = monitor()
    m.feed("air temp", 35, t(0))
    assert m.feed("air temp", 5, t(1)) == ["CLEAR high air_temp", "RAISE low air_temp"]
    assert m.feed("air temp", 35, t(2)) == ["CLEAR low air_temp", "RAISE high air_temp"]


def test_high_only_rule():
    m = monitor()
    assert m.feed("CO2", 1200, t(0)) == ["RAISE high co2"]
    assert m.feed("co2", 1100, t(1)) == []
    assert m.feed("co2", 1099, t(2)) == ["CLEAR high co2"]
    assert m.feed("co2", -100, t(3)) == []


def test_zero_hysteresis_clears_just_below_limit():
    m = GreenhouseMonitor([AlarmRule("rh", high=90)])
    m.feed("rh", 90, t(0))
    assert m.feed("rh", 90, t(1)) == []
    assert m.feed("rh", 89.99, t(2)) == ["CLEAR high rh"]


def test_unknown_sensor_raises_key_error():
    with pytest.raises(KeyError):
        monitor().feed("light", 5, T0)


def test_events_log_and_raise_count():
    m = monitor()
    m.feed("air temp", 30, t(0))
    m.feed("air temp", 20, t(5))
    m.feed("air temp", 9, t(9))
    m.feed("co2", 1300, t(10))
    assert m.events[:2] == [(t(0), "air_temp", "high", "RAISE"), (t(5), "air_temp", "high", "CLEAR")]
    assert m.raise_count("Air Temp") == 2
    assert m.raise_count("co2") == 1


def test_active_sorted():
    m = monitor()
    m.feed("co2", 1300, t(0))
    m.feed("air temp", 5, t(1))
    assert m.active() == [("air_temp", "low"), ("co2", "high")]


def test_alarm_minutes_closed_and_open():
    m = monitor()
    m.feed("air temp", 30, t(0))
    m.feed("co2", 1500, t(10))
    m.feed("air temp", 20, t(30))
    m.feed("air temp", 9, t(60))
    assert m.alarm_minutes("air temp", t(75)) == 45.0
    assert m.alarm_minutes("co2", t(75)) == 65.0


def test_alarm_minutes_none_and_seconds():
    m = monitor()
    assert m.alarm_minutes("co2", t(10)) == 0.0
    m.feed("co2", 1500, T0)
    m.feed("co2", 1000, T0 + timedelta(seconds=90))
    assert m.alarm_minutes("co2", t(100)) == 1.5


def test_monitors_do_not_share_state():
    a, b = monitor(), monitor()
    a.feed("co2", 1500, T0)
    assert b.active() == []
    assert b.events == []


def test_values_inside_band_cause_nothing():
    m = monitor()
    for minute, value in enumerate((11, 20, 29, 10.5)):
        assert m.feed("air temp", value, t(minute)) == []
    assert m.events == []
    assert m.raise_count("air temp") == 0
