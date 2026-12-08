from datetime import datetime, timedelta

import pytest

from subject import (
    Driver,
    Rider,
    candidates,
    cost_share,
    match_all,
    occupancy_pct,
    parse_zone,
    time_fits,
    zone_distance,
)

T = datetime(2026, 5, 4, 7, 0)


def m(minutes):
    return T + timedelta(minutes=minutes)


def drivers():
    return [
        Driver("Omar", "B2", m(10), 2),
        Driver("Lina", "B3", m(5), 1),
        Driver("Adam", "B2", m(20), 3),
    ]


def names(items):
    return [d.name for d in items]


def test_parse_zone():
    assert parse_zone("c12") == (2, 12)
    assert parse_zone(" a1 ") == (0, 1)


def test_parse_zone_errors():
    for bad in ("A0", "1A", "AB3", "A", "A-1", ""):
        with pytest.raises(ValueError):
            parse_zone(bad)


def test_zone_distance():
    assert zone_distance("A1", "C4") == 5
    assert zone_distance("C4", "a1") == 5
    assert zone_distance("D7", "d7") == 0
    assert zone_distance("B9", "B2") == 7


def test_free_seats_and_add_rider():
    d = Driver("Omar", "B2", m(10), 2)
    d.add_rider(Rider("Sara", "B2", T, m(30)))
    assert d.free_seats() == 1
    assert d.riders == ["Sara"]


def test_add_rider_full_and_duplicate():
    d = Driver("Lina", "B3", m(5), 1)
    sara = Rider("Sara", "B2", T, m(30))
    d.add_rider(sara)
    with pytest.raises(ValueError):
        d.add_rider(sara)
    with pytest.raises(ValueError):
        d.add_rider(Rider("Bo", "B2", T, m(30)))
    assert d.riders == ["Sara"]


def test_remove_rider():
    d = Driver("Omar", "B2", m(10), 2)
    d.add_rider(Rider("Sara", "B2", T, m(30)))
    assert d.remove_rider("Sara") is True
    assert d.remove_rider("Sara") is False
    assert d.free_seats() == 2


def test_time_fits_inclusive_window():
    rider = Rider("Sara", "B2", m(10), m(20))
    omar, lina, adam = drivers()
    assert time_fits(omar, rider) is True
    assert time_fits(adam, rider) is True
    assert time_fits(lina, rider) is False
    assert time_fits(adam, Rider("Bo", "B2", m(10), m(19))) is False


def test_candidates_ordering():
    rider = Rider("Sara", "B2", T, m(30))
    assert names(candidates(rider, drivers())) == ["Omar", "Adam", "Lina"]


def test_candidates_name_breaks_tie():
    rider = Rider("Sara", "B2", T, m(30))
    pool = [Driver("Zoe", "B2", m(10), 1), Driver("Ali", "B2", m(10), 1)]
    assert names(candidates(rider, pool)) == ["Ali", "Zoe"]


def test_candidates_distance_limit_inclusive():
    near = Rider("Sara", "D2", T, m(30))
    far = Rider("Bo", "E2", T, m(30))
    assert names(candidates(near, drivers())) == ["Omar", "Adam"]
    assert candidates(far, drivers()) == []
    assert names(candidates(far, drivers(), max_distance=3)) == ["Omar", "Adam"]


def test_candidates_skip_full_cars_and_window():
    pool = drivers()
    pool[0].riders = ["X", "Y"]
    rider = Rider("Sara", "B2", m(6), m(30))
    assert names(candidates(rider, pool)) == ["Adam"]


def test_match_all_assigns_in_rider_order():
    pool = drivers()
    riders = [
        Rider("Bo", "B3", m(2), m(30)),
        Rider("Zed", "B2", T, m(30)),
        Rider("Kim", "B3", m(1), m(30)),
        Rider("Amy", "B2", T, m(30)),
    ]
    assert match_all(pool, riders) == {"Amy": "Omar", "Zed": "Omar", "Kim": "Lina", "Bo": "Adam"}
    assert pool[0].riders == ["Amy", "Zed"]
    assert pool[2].riders == ["Bo"]


def test_match_all_unmatched_rider():
    pool = drivers()
    assert match_all(pool, [Rider("Far", "H9", T, m(30))]) == {"Far": None}
    assert all(d.riders == [] for d in pool)
    assert match_all(pool, []) == {}


def test_occupancy_pct():
    pool = drivers()
    match_all(
        pool,
        [
            Rider("Amy", "B2", T, m(30)),
            Rider("Zed", "B2", T, m(30)),
            Rider("Kim", "B3", m(1), m(30)),
            Rider("Bo", "B3", m(2), m(30)),
        ],
    )
    assert occupancy_pct(pool) == 66.7
    assert occupancy_pct([]) == 0.0
    assert occupancy_pct([Driver("A", "A1", T, 0)]) == 0.0


def test_cost_share_rounds_up_to_cent():
    d = Driver("Omar", "B2", m(10), 3, ["a", "b"])
    assert cost_share(10, d) == 3.34
    assert cost_share(9, d) == 3.0
    assert cost_share(0.3, d) == 0.1


def test_cost_share_counts_driver():
    assert cost_share(7.5, Driver("Omar", "B2", m(10), 3)) == 7.5
    assert cost_share(8, Driver("Omar", "B2", m(10), 3, ["a"])) == 4.0


def test_cost_share_negative():
    with pytest.raises(ValueError):
        cost_share(-1, Driver("Omar", "B2", m(10), 3))
    assert cost_share(0, Driver("Omar", "B2", m(10), 3)) == 0.0


def test_drivers_do_not_share_rider_lists():
    a = Driver("A", "A1", T, 2)
    b = Driver("B", "A1", T, 2)
    a.add_rider(Rider("Sara", "A1", T, T))
    assert b.riders == []
