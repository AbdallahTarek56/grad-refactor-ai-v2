from datetime import date, datetime

import pytest

from subject import (
    ObservingPlan,
    age_to_phase,
    dark_minutes,
    illumination,
    longest_dark_stretch,
    moon_interval,
    overlap_minutes,
    phase_name,
)

DUSK = datetime(2026, 9, 10, 20, 0)
DAWN = datetime(2026, 9, 11, 5, 0)


def ev(hour, minute=0):
    return datetime(2026, 9, 10, hour, minute)


def mo(hour, minute=0):
    return datetime(2026, 9, 11, hour, minute)


def test_age_to_phase():
    assert age_to_phase(0) == 0.0
    assert age_to_phase(14.765) == 0.5
    assert age_to_phase(29.53) == 0.0
    assert age_to_phase(36.9125) == 0.25
    with pytest.raises(ValueError):
        age_to_phase(-1)


def test_illumination_values():
    assert illumination(0) == 0.0
    assert illumination(0.5) == 1.0
    assert illumination(0.25) == 0.5
    assert illumination(0.75) == 0.5
    assert illumination(0.1) == 0.095


def test_illumination_phase_range():
    for phase in (1.0, -0.01):
        with pytest.raises(ValueError):
            illumination(phase)


def test_phase_name_bounds():
    assert phase_name(0) == "new"
    assert phase_name(0.0299) == "new"
    assert phase_name(0.03) == "waxing crescent"
    assert phase_name(0.22) == "first quarter"
    assert phase_name(0.28) == "waxing gibbous"
    assert phase_name(0.47) == "full"
    assert phase_name(0.53) == "waning gibbous"


def test_phase_name_waning_side():
    assert phase_name(0.78) == "waning crescent"
    assert phase_name(0.9699) == "waning crescent"
    assert phase_name(0.97) == "new"
    with pytest.raises(ValueError):
        phase_name(1)


def test_moon_interval_moves_set_to_next_day():
    assert moon_interval(ev(23), ev(10)) == (ev(23), mo(10))
    assert moon_interval(ev(8), ev(19)) == (ev(8), ev(19))
    assert moon_interval(ev(8), ev(8)) == (ev(8), mo(8))


def test_overlap_minutes():
    assert overlap_minutes(ev(1), ev(3), ev(2), ev(4)) == 60
    assert overlap_minutes(ev(2), ev(4), ev(1), ev(3)) == 60
    assert overlap_minutes(ev(1), ev(2), ev(2), ev(3)) == 0
    assert overlap_minutes(ev(1), ev(2), ev(5), ev(6)) == 0
    assert overlap_minutes(ev(1), ev(9), ev(2), ev(3, 30)) == 90


def test_dark_minutes_bright_moon():
    assert dark_minutes(DUSK, DAWN, ev(23), ev(10), 0.5) == 180


def test_dark_minutes_dim_moon_ignored():
    assert dark_minutes(DUSK, DAWN, ev(23), ev(10), 0.1) == 540


def test_dark_minutes_bright_limit_is_strict():
    assert dark_minutes(DUSK, DAWN, ev(23), ev(10), 0.25, bright_limit=0.5) == 540
    assert dark_minutes(DUSK, DAWN, ev(23), ev(10), 0.25, bright_limit=0.49) == 180


def test_dark_minutes_moon_below_horizon_and_errors():
    assert dark_minutes(DUSK, DAWN, ev(8), ev(19), 0.5) == 540
    with pytest.raises(ValueError):
        dark_minutes(DAWN, DUSK, ev(23), ev(10), 0.5)
    with pytest.raises(ValueError):
        dark_minutes(DUSK, DUSK, ev(23), ev(10), 0.5)


def test_longest_dark_stretch_before_moonrise():
    assert longest_dark_stretch(DUSK, DAWN, ev(23), ev(10)) == (DUSK, ev(23))


def test_longest_dark_stretch_after_moonset():
    assert longest_dark_stretch(DUSK, DAWN, ev(21), ev(2)) == (mo(2), DAWN)


def test_longest_dark_stretch_tie_and_none():
    assert longest_dark_stretch(DUSK, DAWN, ev(21), ev(4)) == (DUSK, ev(21))
    assert longest_dark_stretch(DUSK, DAWN, ev(19), ev(6)) is None
    assert longest_dark_stretch(DUSK, DAWN, ev(8), ev(19)) == (DUSK, DAWN)


def test_plan_add_night_scores():
    plan = ObservingPlan()
    assert plan.add_night(date(2026, 9, 10), 540, 25) == 405
    assert plan.add_night(date(2026, 9, 11), 540, 100) == 0
    assert plan.add_night(date(2026, 9, 12), 540, 0) == 540
    assert plan.add_night(date(2026, 9, 13), 335, 50) == 168


def test_plan_add_night_validation_and_replace():
    plan = ObservingPlan()
    for dark, cloud in ((540, 101), (540, -1), (-1, 10)):
        with pytest.raises(ValueError):
            plan.add_night(date(2026, 9, 10), dark, cloud)
    plan.add_night(date(2026, 9, 10), 100, 0)
    plan.add_night(date(2026, 9, 10), 200, 0)
    assert plan.nights == {date(2026, 9, 10): 200}


def test_best_nights_order_and_filters():
    plan = ObservingPlan()
    d1, d2, d3, d4 = (date(2026, 9, d) for d in (10, 11, 12, 13))
    plan.add_night(d3, 540, 25)
    plan.add_night(d1, 540, 25)
    plan.add_night(d2, 540, 0)
    plan.add_night(d4, 540, 100)
    assert plan.best_nights() == [d2, d1, d3]
    assert plan.best_nights(count=1) == [d2]
    assert plan.best_nights(count=10, min_score=0) == [d2, d1, d3, d4]
    assert plan.best_nights(min_score=405) == [d2, d1, d3]
    assert plan.best_nights(min_score=406) == [d2]


def test_plans_do_not_share_nights():
    a, b = ObservingPlan(), ObservingPlan()
    a.add_night(date(2026, 9, 10), 100, 0)
    assert b.nights == {}
    assert b.best_nights() == []
