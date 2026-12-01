import pytest

from subject import Route, Stop, fare_zones, haversine_km


def route():
    return Route(
        "7",
        [
            Stop("A", "Alpha", 30.00, 31.0),
            Stop("B", "Beta", 30.01, 31.0),
            Stop("C", "Gamma", 30.03, 31.0),
            Stop("D", "Delta", 30.04, 31.0),
            Stop("E", "Epsilon", 30.07, 31.0),
        ],
    )


def test_haversine_known_values():
    assert haversine_km(0, 0, 0, 1) == 111.195
    assert haversine_km(51.5, -0.12, 48.85, 2.35) == 343.128
    assert haversine_km(30.02, 31.0, 30.0, 31.0) == 2.224
    assert haversine_km(10, 10, 10, 10) == 0.0


def test_haversine_range_checks():
    assert haversine_km(90, 180, 90, -180) == 0.0
    for args in ((90.1, 0, 0, 0), (0, 0, -90.5, 0), (0, -180.5, 0, 0), (0, 0, 0, 181)):
        with pytest.raises(ValueError):
            haversine_km(*args)


def test_fare_zones_boundaries():
    assert fare_zones(0) == 1
    assert fare_zones(3.0) == 1
    assert fare_zones(3.001) == 2
    assert fare_zones(6.0) == 2
    assert fare_zones(6.0001) == 3


def test_fare_zones_custom_and_errors():
    assert fare_zones(0.3, 0.1) == 3
    assert fare_zones(5, 2) == 3
    with pytest.raises(ValueError):
        fare_zones(-0.1)
    with pytest.raises(ValueError):
        fare_zones(1, 0)


def test_add_stop_returns_index_and_rejects_duplicate():
    r = Route("9")
    assert r.add_stop(Stop("X1", "One", 0, 0)) == 0
    assert r.add_stop(Stop("X2", "Two", 0, 1)) == 1
    with pytest.raises(ValueError):
        r.add_stop(Stop("x1", "Again", 1, 1))
    assert len(r.stops) == 2


def test_stop_index_case_insensitive():
    r = route()
    assert r.stop_index("c") == 2
    assert r.stop_index("E") == 4
    with pytest.raises(KeyError):
        r.stop_index("Z")


def test_segment_and_cumulative_km():
    r = route()
    assert r.segment_km() == [1.112, 2.224, 1.112, 3.336]
    assert r.cumulative_km() == [0.0, 1.112, 3.336, 4.448, 7.784]


def test_cumulative_small_routes():
    assert Route("0").cumulative_km() == []
    assert Route("1", [Stop("A", "a", 1, 1)]).cumulative_km() == [0.0]
    assert Route("1", [Stop("A", "a", 1, 1)]).segment_km() == []


def test_distance_between_forward():
    r = route()
    assert r.distance_between("B", "D") == 3.336
    assert r.distance_between("a", "e") == 7.784
    assert r.distance_between("C", "C") == 0.0


def test_distance_between_backwards_and_unknown():
    r = route()
    with pytest.raises(ValueError):
        r.distance_between("D", "B")
    with pytest.raises(KeyError):
        r.distance_between("A", "Q")


def test_travel_minutes_with_dwell():
    r = route()
    assert r.travel_minutes("A", "E") == 25
    assert r.travel_minutes("B", "D") == 11
    assert r.travel_minutes("A", "B") == 4


def test_travel_minutes_speed_and_dwell_parameters():
    r = route()
    assert r.travel_minutes("A", "E", dwell_seconds=0) == 24
    assert r.travel_minutes("A", "E", 40) == 14
    assert r.travel_minutes("A", "B", speed_kmh=66.72, dwell_seconds=0) == 1
    assert r.travel_minutes("C", "C") == 0


def test_travel_minutes_bad_speed():
    with pytest.raises(ValueError):
        route().travel_minutes("A", "B", speed_kmh=0)


def test_nearest_stop_and_tie():
    r = route()
    assert r.nearest_stop(30.0, 31.0) == ("A", 0.0)
    assert r.nearest_stop(30.02, 31.0) == ("B", 1.112)
    assert r.nearest_stop(30.055, 31.0) == ("D", 1.668)


def test_nearest_stop_empty():
    with pytest.raises(ValueError):
        Route("0").nearest_stop(0, 0)


def test_longest_hop():
    assert route().longest_hop() == ("D", "E", 3.336)
    assert Route("0").longest_hop() is None


def test_longest_hop_tie_first():
    r = Route("2", [Stop("P", "p", 0, 0), Stop("Q", "q", 0.01, 0), Stop("R", "r", 0.02, 0)])
    assert r.longest_hop() == ("P", "Q", 1.112)


def test_routes_do_not_share_stops():
    a, b = Route("1"), Route("2")
    a.add_stop(Stop("A", "a", 0, 0))
    assert b.stops == []
