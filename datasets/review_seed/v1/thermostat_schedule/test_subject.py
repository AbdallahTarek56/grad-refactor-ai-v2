from datetime import date, datetime, time

import pytest

from subject import (
    Period,
    WeeklySchedule,
    clamp_setpoint,
    parse_day,
    parse_hhmm,
    week_start,
)

# 2026-01-05 is a Monday.


def make_schedule():
    s = WeeklySchedule()
    s.set_period("mon", "06:30", 21)
    s.set_period("mon", "22:00", 17)
    s.set_period("wed", "07:00", 20)
    return s


def test_parse_day_full_short_and_case():
    assert parse_day("Monday") == 0
    assert parse_day("  SUN ") == 6
    assert parse_day("wed") == 2


def test_parse_day_rejects_unknown_and_partial():
    with pytest.raises(ValueError):
        parse_day("tues")
    with pytest.raises(ValueError):
        parse_day("")


def test_parse_hhmm_bounds():
    assert parse_hhmm("00:00") == time(0, 0)
    assert parse_hhmm("23:59") == time(23, 59)
    for bad in ("24:00", "12:60", "1230", "ab:cd", "-1:00"):
        with pytest.raises(ValueError):
            parse_hhmm(bad)


def test_clamp_setpoint_limits_inclusive():
    assert clamp_setpoint(30.0) == 30.0
    assert clamp_setpoint(30.4) == 30.0
    assert clamp_setpoint(5.0) == 5.0
    assert clamp_setpoint(4.9) == 5.0


def test_clamp_setpoint_rounds_half_up():
    assert clamp_setpoint(20.25) == 20.5
    assert clamp_setpoint(20.24) == 20.0
    assert clamp_setpoint(20.75) == 21.0


def test_clamp_setpoint_custom_and_bad_range():
    assert clamp_setpoint(12, 15, 25) == 15
    assert clamp_setpoint(26, 15, 25) == 25
    assert clamp_setpoint(15, 15, 15) == 15
    with pytest.raises(ValueError):
        clamp_setpoint(20, 25, 15)


def test_set_period_sorted_and_replaced():
    s = WeeklySchedule()
    s.set_period("tue", "18:00", 21)
    s.set_period("tue", "06:00", 19)
    s.set_period("tue", "18:00", 22.2)
    assert s.periods("tue") == [Period(time(6, 0), 19.0), Period(time(18, 0), 22.0)]


def test_set_period_clamps_and_returns():
    s = WeeklySchedule()
    assert s.set_period("fri", "08:15", 40) == Period(time(8, 15), 30.0)


def test_periods_returns_copy():
    s = make_schedule()
    s.periods("mon").clear()
    assert len(s.periods("mon")) == 2
    assert s.periods("sat") == []


def test_remove_period():
    s = make_schedule()
    assert s.remove_period("mon", "22:00") is True
    assert s.remove_period("mon", "22:00") is False
    assert s.periods("mon") == [Period(time(6, 30), 21.0)]


def test_setpoint_at_exact_start_and_before():
    s = make_schedule()
    assert s.setpoint_at(datetime(2026, 1, 5, 6, 30)) == 21.0
    assert s.setpoint_at(datetime(2026, 1, 5, 6, 29)) == 20.0  # carried from Wednesday
    assert s.setpoint_at(datetime(2026, 1, 5, 21, 59)) == 21.0
    assert s.setpoint_at(datetime(2026, 1, 5, 22, 0)) == 17.0


def test_setpoint_at_carries_over_days():
    s = make_schedule()
    assert s.setpoint_at(datetime(2026, 1, 6, 12, 0)) == 17.0  # Tuesday from Monday night
    assert s.setpoint_at(datetime(2026, 1, 7, 6, 59)) == 17.0
    assert s.setpoint_at(datetime(2026, 1, 11, 23, 0)) == 20.0  # Sunday from Wednesday


def test_setpoint_at_empty_uses_default():
    assert WeeklySchedule(18.5).setpoint_at(datetime(2026, 1, 5, 12, 0)) == 18.5
    assert WeeklySchedule().setpoint_at(datetime(2026, 1, 5, 12, 0)) == 16.0


def test_setpoint_single_day_wraps_to_itself():
    s = WeeklySchedule()
    s.set_period("thu", "09:00", 22)
    s.set_period("thu", "20:00", 18)
    assert s.setpoint_at(datetime(2026, 1, 8, 8, 0)) == 18.0


def test_next_change_strictly_after():
    s = make_schedule()
    assert s.next_change(datetime(2026, 1, 5, 6, 30)) == datetime(2026, 1, 5, 22, 0)
    assert s.next_change(datetime(2026, 1, 5, 6, 29)) == datetime(2026, 1, 5, 6, 30)
    assert s.next_change(datetime(2026, 1, 5, 22, 0)) == datetime(2026, 1, 7, 7, 0)


def test_next_change_wraps_week_and_empty():
    s = make_schedule()
    assert s.next_change(datetime(2026, 1, 7, 8, 0)) == datetime(2026, 1, 12, 6, 30)
    assert WeeklySchedule().next_change(datetime(2026, 1, 7, 8, 0)) is None
    only = WeeklySchedule()
    only.set_period("wed", "07:00", 20)
    assert only.next_change(datetime(2026, 1, 7, 7, 0)) == datetime(2026, 1, 14, 7, 0)


def test_copy_day_selected_targets():
    s = make_schedule()
    assert s.copy_day("mon", ["tue", "mon", "fri"]) == 2
    assert s.periods("fri") == s.periods("mon")
    assert s.periods("wed") == [Period(time(7, 0), 20.0)]


def test_copy_day_all_and_copy_is_independent():
    s = make_schedule()
    assert s.copy_day("wed") == 6
    s.set_period("thu", "12:00", 25)
    assert s.periods("wed") == [Period(time(7, 0), 20.0)]
    assert len(s.periods("thu")) == 2


def test_heating_degree_hours():
    s = make_schedule()
    # Monday: 00:00-06:30 at 20 (from Wed), 06:30-22:00 at 21, 22:00-24:00 at 17
    # outside 10: 10*6.5 + 11*15.5 + 7*2 = 65 + 170.5 + 14
    assert s.heating_degree_hours("mon", 10) == 249.5


def test_heating_degree_hours_skips_negative_gaps():
    s = make_schedule()
    # outside 18: only 20 and 21 count: 2*6.5 + 3*15.5
    assert s.heating_degree_hours("mon", 18) == 59.5
    assert s.heating_degree_hours("mon", 21) == 0.0
    assert WeeklySchedule().heating_degree_hours("sat", 15) == 24.0


def test_heating_degree_hours_rounds():
    s = WeeklySchedule()
    s.set_period("sat", "00:00", 20)
    s.set_period("sat", "00:20", 15)
    # 1 degree for 20 minutes = 0.333.. hours
    assert s.heating_degree_hours("sat", 19) == 0.33


def test_instances_do_not_share_state():
    a = WeeklySchedule()
    b = WeeklySchedule()
    a.set_period("mon", "06:00", 20)
    assert b.periods("mon") == []


def test_week_start():
    assert week_start(date(2026, 1, 5)) == date(2026, 1, 5)
    assert week_start(date(2026, 1, 11)) == date(2026, 1, 5)
    assert week_start(date(2026, 1, 12)) == date(2026, 1, 12)
