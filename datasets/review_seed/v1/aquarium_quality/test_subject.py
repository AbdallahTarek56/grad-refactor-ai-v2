from datetime import date

import pytest

from subject import Tank, classify, fahrenheit_to_celsius, normalize_param

D1, D2, D3, D4 = (date(2026, 8, d) for d in (1, 8, 15, 22))


def fresh_with_nitrates(*values):
    tank = Tank("Community", "freshwater", 100)
    for day, value in zip((D1, D2, D3, D4), values):
        tank.record(day, {"nitrate": value})
    return tank


def test_fahrenheit_to_celsius():
    assert fahrenheit_to_celsius(77) == 25.0
    assert fahrenheit_to_celsius(32) == 0.0
    assert fahrenheit_to_celsius(80.6) == 27.0
    assert fahrenheit_to_celsius(212) == 100.0


def test_normalize_param():
    assert normalize_param(" NO3 ") == "nitrate"
    assert normalize_param("pH") == "ph"
    assert normalize_param("Temperature") == "temp_c"
    assert normalize_param("NH3") == "ammonia"


def test_classify_inside_inclusive():
    assert classify(7.0, 6.5, 7.5) == "ok"
    assert classify(6.5, 6.5, 7.5) == "ok"
    assert classify(7.5, 6.5, 7.5) == "ok"


def test_classify_warn_band_both_sides():
    assert classify(7.6, 6.5, 7.5) == "warn"
    assert classify(7.61, 6.5, 7.5) == "critical"
    assert classify(6.4, 6.5, 7.5) == "warn"
    assert classify(6.39, 6.5, 7.5) == "critical"


def test_classify_margin_parameter_and_bad_range():
    assert classify(44, 0, 40) == "warn"
    assert classify(44.5, 0, 40) == "critical"
    assert classify(7.51, 6.5, 7.5, margin_pct=0) == "critical"
    assert classify(50, 0, 40, margin_pct=25) == "warn"
    with pytest.raises(ValueError):
        classify(1, 2, 1)


def test_tank_validation():
    assert Tank("Main", " Reef ", 200).kind == "reef"
    with pytest.raises(ValueError):
        Tank("Main", "pond", 200)
    with pytest.raises(ValueError):
        Tank("Main", "reef", 0)


def test_record_statuses_and_conversion():
    tank = Tank("Main", "reef", 200)
    result = tank.record(D1, {"temp_f": 77, "pH": 8.1, "NO3": 11})
    assert result == {"temp_c": "ok", "ph": "ok", "nitrate": "warn"}
    assert tank.tests[D1] == {"temp_c": 25.0, "ph": 8.1, "nitrate": 11}


def test_record_kind_specific_ranges():
    fresh = Tank("F", "freshwater", 50)
    reef = Tank("R", "reef", 50)
    assert fresh.record(D1, {"ph": 8.1}) == {"ph": "critical"}
    assert reef.record(D1, {"ph": 8.1}) == {"ph": "ok"}


def test_record_unknown_param_stores_nothing():
    tank = Tank("Main", "reef", 200)
    with pytest.raises(ValueError):
        tank.record(D2, {"ph": 8.1, "salinity": 1.025})
    assert tank.tests == {}


def test_record_same_date_merges():
    tank = Tank("Main", "reef", 200)
    tank.record(D1, {"ph": 8.1, "nitrate": 5})
    assert tank.record(D1, {"ammonia": 0.2, "nitrate": 6}) == {"ammonia": "critical", "nitrate": "ok"}
    assert tank.tests[D1] == {"ph": 8.1, "nitrate": 6, "ammonia": 0.2}


def test_worst_status():
    tank = Tank("Main", "reef", 200)
    tank.record(D1, {"ph": 8.1, "nitrate": 11})
    assert tank.worst_status(D1) == "warn"
    tank.record(D1, {"ammonia": 0.2})
    assert tank.worst_status(D1) == "critical"
    tank.record(D2, {"ph": 8.2})
    assert tank.worst_status(D2) == "ok"
    with pytest.raises(KeyError):
        tank.worst_status(D3)


def test_history_sorted_and_skips_missing():
    tank = Tank("Main", "freshwater", 100)
    tank.record(D3, {"nitrate": 15})
    tank.record(D1, {"nitrate": 5})
    tank.record(D2, {"ph": 7})
    assert tank.history("NO3") == [(D1, 5), (D3, 15)]
    assert tank.history("ammonia") == []


def test_trend_threshold_exclusive():
    assert fresh_with_nitrates(10, 11, 12.1).trend("nitrate") == "rising"
    assert fresh_with_nitrates(10, 12).trend("nitrate") == "steady"
    assert fresh_with_nitrates(10, 8).trend("nitrate") == "steady"
    assert fresh_with_nitrates(10, 7.9).trend("nitrate") == "falling"


def test_trend_window():
    tank = fresh_with_nitrates(30, 10, 11, 12.5)
    assert tank.trend("nitrate") == "rising"
    assert tank.trend("nitrate", last_n=4) == "falling"
    assert fresh_with_nitrates(30).trend("nitrate") == "steady"
    assert Tank("x", "reef", 10).trend("ph") == "steady"


def test_water_change_liters():
    assert fresh_with_nitrates(40).water_change_liters("nitrate", 20) == 50
    assert fresh_with_nitrates(40).water_change_liters("nitrate", 30) == 25
    assert fresh_with_nitrates(40, 30).water_change_liters("nitrate", 20) == 34


def test_water_change_none_needed():
    assert fresh_with_nitrates(20).water_change_liters("nitrate", 20) == 0
    assert fresh_with_nitrates(10).water_change_liters("nitrate", 20) == 0
    assert fresh_with_nitrates(20).water_change_liters("nitrate", 0) == 100


def test_water_change_errors():
    tank = fresh_with_nitrates(20)
    with pytest.raises(ValueError):
        tank.water_change_liters("nitrate", -1)
    with pytest.raises(ValueError):
        tank.water_change_liters("ammonia", 0.1)


def test_tanks_do_not_share_tests():
    a = Tank("A", "reef", 10)
    b = Tank("B", "reef", 10)
    a.record(D1, {"ph": 8.2})
    assert b.tests == {}
