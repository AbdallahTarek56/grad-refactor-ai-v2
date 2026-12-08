from datetime import date, time

from catering.staffing import (
    Shift,
    build_rota,
    chefs_needed,
    event_shift_times,
    over_limit,
    servers_needed,
    shift_hours,
)


def test_daytime_shift_hours():
    assert shift_hours(time(16, 0), time(23, 30)) == 7.5


def test_staff_numbers():
    assert servers_needed(60) == 3
    assert servers_needed(61) == 4
    assert chefs_needed(60) == 2


def test_shift_covers_setup_and_clearing(make_event):
    assert event_shift_times(make_event()) == (time(16, 0), time(23, 0))


def test_rota_picks_enough_staff(make_event):
    rota = build_rota(make_event(45), ["Ana", "Ben", "Cai", "Dee"], ["Eli", "Fay"], seed=7)
    assert sum(1 for shift in rota if shift.role == "server") == 3
    assert sum(1 for shift in rota if shift.role == "chef") == 2


def test_over_limit():
    day = date(2026, 6, 8)
    shifts = [Shift("Ana", "server", day, time(8, 0), time(20, 0)) for _ in range(4)]
    shifts.append(Shift("Ben", "server", day, time(8, 0), time(20, 0)))
    shifts.append(Shift("Ana", "server", day, time(10, 0), time(12, 0)))
    assert over_limit(shifts) == ["Ana"]
