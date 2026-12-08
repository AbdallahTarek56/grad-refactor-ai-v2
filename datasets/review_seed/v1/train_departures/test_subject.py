from datetime import date, datetime, time

import pytest

from subject import Departure, Timetable, format_countdown, minutes_until, parse_days

MON = date(2026, 3, 2)
SAT = date(2026, 3, 7)


def mon(hour, minute=0, second=0):
    return datetime(2026, 3, 2, hour, minute, second)


def table():
    tt = Timetable()
    tt.add(Departure("IC1", "Central", time(7, 15), "Harbor", parse_days("Mo-Fr"), "2"))
    tt.add(Departure("IC3", "Central", time(7, 45), "Airport", parse_days("daily")))
    tt.add(Departure("RE5", "Central", time(9, 0), "Harbor", parse_days("Sa,Su")))
    tt.add(Departure("S7", "Central", time(7, 15), "Airport", parse_days("Mo-Fr")))
    tt.add(Departure("IC1", "North", time(7, 40), "Harbor", parse_days("Mo-Fr")))
    return tt


def trains(deps):
    return [d.train for d in deps]


def test_parse_days_forms():
    assert parse_days("Mo-Fr") == frozenset({0, 1, 2, 3, 4})
    assert parse_days("sa, SU") == frozenset({5, 6})
    assert parse_days(" Daily ") == frozenset(range(7))
    assert parse_days("Mo-We,Sa") == frozenset({0, 1, 2, 5})


def test_parse_days_wrap_and_single():
    assert parse_days("Fr-Mo") == frozenset({4, 5, 6, 0})
    assert parse_days("Mo-Mo") == frozenset({0})
    assert parse_days("Th") == frozenset({3})


def test_parse_days_errors():
    for spec in ("", "Mon", "Mo-Xx", "Mo,,Tu"):
        with pytest.raises(ValueError):
            parse_days(spec)


def test_minutes_until_rounds_up():
    assert minutes_until(mon(7), mon(7, 15)) == 15
    assert minutes_until(mon(7), mon(7, 15, 1)) == 16
    assert minutes_until(mon(7), mon(7)) == 0
    with pytest.raises(ValueError):
        minutes_until(mon(7, 1), mon(7))


def test_format_countdown():
    assert format_countdown(0) == "now"
    assert format_countdown(1) == "1 min"
    assert format_countdown(59) == "59 min"
    assert format_countdown(60) == "1 h 00 min"
    assert format_countdown(125) == "2 h 05 min"
    with pytest.raises(ValueError):
        format_countdown(-1)


def test_add_rejects_same_train_same_station():
    tt = table()
    with pytest.raises(ValueError):
        tt.add(Departure("IC1", "CENTRAL", time(8, 0), "Harbor", parse_days("daily")))
    assert len(tt.departures) == 5


def test_departures_on_filters_day_and_orders():
    tt = table()
    assert trains(tt.departures_on("central", MON)) == ["IC1", "S7", "IC3"]
    assert trains(tt.departures_on("Central", SAT)) == ["IC3", "RE5"]
    assert tt.departures_on("Nowhere", MON) == []


def test_next_departure_inclusive_now():
    tt = table()
    when, dep = tt.next_departure("Central", mon(7, 15))
    assert (when, dep.train) == (mon(7, 15), "IC1")
    when, dep = tt.next_departure("Central", mon(7, 16))
    assert (when, dep.train) == (mon(7, 45), "IC3")


def test_next_departure_destination_rolls_to_next_day():
    tt = table()
    when, dep = tt.next_departure("Central", mon(7, 16), destination="HARBOR")
    assert (when, dep.train) == (datetime(2026, 3, 3, 7, 15), "IC1")


def test_next_departure_min_minutes_inclusive():
    tt = table()
    when, dep = tt.next_departure("Central", mon(7, 15), min_minutes=30)
    assert (when, dep.train) == (mon(7, 45), "IC3")
    when, dep = tt.next_departure("Central", mon(7, 15), min_minutes=31)
    assert when == datetime(2026, 3, 3, 7, 15)


def test_next_departure_weekend_rollover():
    tt = table()
    when, dep = tt.next_departure("Central", datetime(2026, 3, 7, 9, 1))
    assert (when, dep.train) == (datetime(2026, 3, 8, 7, 45), "IC3")


def test_next_departure_none():
    assert Timetable().next_departure("Central", mon(7)) is None
    assert table().next_departure("Central", mon(7), destination="Moon") is None


def test_delay_moves_train_later():
    tt = table()
    tt.set_delay("IC1", 40)
    when, dep = tt.next_departure("Central", mon(7))
    assert (when, dep.train) == (mon(7, 15), "S7")
    when, dep = tt.next_departure("Central", mon(7), destination="Harbor")
    assert (when, dep.train) == (mon(7, 55), "IC1")


def test_delay_reorders_and_keeps_late_train_catchable():
    tt = table()
    tt.set_delay("S7", 45)
    assert tt.next_departure("Central", mon(7, 16))[1].train == "IC3"
    when, dep = tt.next_departure("Central", mon(7, 46))
    assert (when, dep.train) == (mon(8, 0), "S7")


def test_set_delay_zero_and_negative():
    tt = table()
    tt.set_delay("IC1", 5)
    assert tt.delays == {"IC1": 5}
    tt.set_delay("IC1", 0)
    assert tt.delays == {}
    with pytest.raises(ValueError):
        tt.set_delay("IC1", -1)


def test_expected_time():
    tt = table()
    dep = tt.departures_on("Central", MON)[0]
    assert tt.expected_time(dep, MON) == mon(7, 15)
    tt.set_delay("IC1", 50)
    assert tt.expected_time(dep, MON) == mon(8, 5)


def test_board_lists_and_counts():
    tt = table()
    assert tt.board("central", mon(7, 15)) == [
        "07:15 IC1 Harbor",
        "07:15 S7 Airport",
        "07:45 IC3 Airport",
    ]
    assert tt.board("central", mon(7, 15), count=1) == ["07:15 IC1 Harbor"]
    assert tt.board("central", mon(7, 46)) == []


def test_board_shows_delay_and_drops_gone_trains():
    tt = table()
    tt.set_delay("IC1", 40)
    assert tt.board("Central", mon(7, 20)) == ["07:45 IC3 Airport", "07:15 IC1 Harbor (+40)"]


def test_timetables_do_not_share_state():
    a, b = table(), Timetable()
    a.set_delay("IC1", 5)
    assert b.delays == {}
    assert b.departures == []
