from datetime import datetime

import pytest

from subject import (
    ConnectionRules,
    Leg,
    check_itinerary,
    connection_kind,
    flight_minutes,
    layover_minutes,
    tightest_connection,
    to_utc,
    total_trip_minutes,
)


def at(hour, minute=0, day=10):
    return datetime(2026, 4, day, hour, minute)


L1 = Leg("XY100", "CAI", "IST", at(8), at(11), 120, 180, True)
L2 = Leg("XY200", "ist", "FRA", at(12, 30), at(14, 30), 180, 60, True)
L3 = Leg("DM300", "FRA", "MUC", at(15, 15), at(16, 15), 60, 60)
D1 = Leg("DM1", "FRA", "MUC", at(8), at(9), 60, 60)


def d2(hour, minute, day=10):
    return Leg("DM2", "MUC", "HAM", at(hour, minute, day), at(hour + 1, minute, day), 60, 60)


def test_to_utc():
    assert to_utc(at(8), 120) == at(6)
    assert to_utc(at(8), -300) == at(13)
    assert to_utc(at(8), 0) == at(8)


def test_flight_minutes_across_zones():
    assert flight_minutes(L1) == 120
    assert flight_minutes(L2) == 240


def test_flight_minutes_rejects_backwards():
    with pytest.raises(ValueError):
        flight_minutes(Leg("B1", "A", "B", at(10), at(11), 0, 120))
    with pytest.raises(ValueError):
        flight_minutes(Leg("B2", "A", "B", at(10), at(12), 0, 120))


def test_connection_kind():
    assert connection_kind(L1, L2) == "international"
    assert connection_kind(L2, L3) == "international"
    assert connection_kind(L3, L2) == "international"
    assert connection_kind(D1, d2(9, 45)) == "domestic"


def test_layover_minutes_and_order():
    assert layover_minutes(L1, L2) == 90
    assert layover_minutes(D1, d2(9, 45)) == 45
    assert layover_minutes(D1, d2(8, 30)) == -30
    with pytest.raises(ValueError):
        layover_minutes(d2(9, 45), D1)


def test_rules_defaults_and_override():
    rules = ConnectionRules()
    assert rules.minimum_for("muc", "domestic") == 45
    rules.set_minimum("muc", "domestic", 30)
    assert rules.minimum_for("MUC", "domestic") == 30
    assert rules.minimum_for("MUC", "international") == 90
    assert rules.minimum_for("FRA", "domestic") == 45


def test_rules_validation():
    rules = ConnectionRules()
    with pytest.raises(ValueError):
        rules.set_minimum("MUC", "regional", 30)
    with pytest.raises(ValueError):
        rules.set_minimum("MUC", "domestic", -1)
    with pytest.raises(ValueError):
        rules.minimum_for("MUC", "Domestic")
    assert rules.overrides == {}


def test_custom_defaults_are_copied():
    custom = {"domestic": 60, "international": 120}
    rules = ConnectionRules(custom)
    custom["domestic"] = 5
    assert rules.minimum_for("X", "domestic") == 60
    assert ConnectionRules().defaults == {"domestic": 45, "international": 90}


def test_check_minimum_is_inclusive():
    rules = ConnectionRules()
    assert check_itinerary([L1, L2], rules) == []
    assert check_itinerary([D1, d2(9, 45)], rules) == []
    assert check_itinerary([D1, d2(9, 44)], rules) == ["short at MUC: 44 < 45"]


def test_check_international_minimum_applies_to_mixed_pair():
    assert check_itinerary([L1, L2, L3], ConnectionRules()) == ["short at FRA: 45 < 90"]


def test_check_short_international():
    early = Leg("XY200", "IST", "FRA", at(12, 29), at(14, 30), 180, 60, True)
    assert check_itinerary([L1, early], ConnectionRules()) == ["short at IST: 89 < 90"]


def test_check_maximum_inclusive():
    rules = ConnectionRules()
    assert check_itinerary([D1, d2(9, 0, day=11)], rules) == []
    assert check_itinerary([D1, d2(9, 1, day=11)], rules) == ["long at MUC: 1441 > 1440"]
    tight = ConnectionRules(max_layover=60)
    assert check_itinerary([D1, d2(10, 1)], tight) == ["long at MUC: 61 > 60"]


def test_check_break_and_continues():
    problems = check_itinerary([D1, L2, L3], ConnectionRules())
    assert problems == ["break at 2", "short at FRA: 45 < 90"]
    assert check_itinerary([], ConnectionRules()) == []
    assert check_itinerary([L1], ConnectionRules()) == []


def test_check_uses_override():
    rules = ConnectionRules()
    rules.set_minimum("MUC", "domestic", 30)
    assert check_itinerary([D1, d2(9, 30)], rules) == []
    assert check_itinerary([D1, d2(9, 29)], rules) == ["short at MUC: 29 < 30"]


def test_total_trip_minutes():
    assert total_trip_minutes([L1, L2]) == 450
    assert total_trip_minutes([L1]) == 120
    assert total_trip_minutes([]) == 0


def test_tightest_connection():
    rules = ConnectionRules()
    assert tightest_connection([L1, L2, L3], rules) == ("FRA", -45)
    assert tightest_connection([D1, d2(10, 0)], rules) == ("MUC", 15)
    assert tightest_connection([L1], rules) is None


def test_tightest_connection_tie_keeps_first():
    rules = ConnectionRules()
    a = Leg("A1", "AAA", "BBB", at(6), at(7))
    b = Leg("B1", "bbb", "CCC", at(7, 45), at(8, 30))
    c = Leg("C1", "CCC", "DDD", at(9, 15), at(10))
    assert tightest_connection([a, b, c], rules) == ("BBB", 0)


def test_rules_instances_do_not_share_overrides():
    a, b = ConnectionRules(), ConnectionRules()
    a.set_minimum("FRA", "domestic", 10)
    assert b.minimum_for("FRA", "domestic") == 45
