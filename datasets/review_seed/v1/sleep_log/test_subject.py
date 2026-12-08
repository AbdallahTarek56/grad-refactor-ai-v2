from datetime import date, datetime

import pytest

from subject import (
    SleepJournal,
    average_minutes,
    bedtime_spread,
    format_minutes,
    longest_streak,
    parse_record,
    sleep_debt,
    weekly_average,
)


def n(day):
    return date(2026, 3, day)


def test_parse_record_crosses_midnight():
    r = parse_record(n(2), "23:30-07:15", 2)
    assert r.bedtime == datetime(2026, 3, 2, 23, 30)
    assert r.wake == datetime(2026, 3, 3, 7, 15)
    assert r.minutes == 465
    assert r.awakenings == 2


def test_parse_record_after_midnight_bedtime():
    r = parse_record(n(2), "00:30-08:00")
    assert r.bedtime == datetime(2026, 3, 3, 0, 30)
    assert r.minutes == 450


def test_parse_record_noon_boundary():
    assert parse_record(n(2), "12:00-13:00").bedtime == datetime(2026, 3, 2, 12, 0)
    r = parse_record(n(2), "11:59-13:00")
    assert r.bedtime == datetime(2026, 3, 3, 11, 59)
    assert r.minutes == 61


def test_parse_record_max_length_inclusive():
    assert parse_record(n(2), "22:00-14:00").minutes == 960
    with pytest.raises(ValueError):
        parse_record(n(2), "22:00-14:01")


def test_parse_record_rejects_bad_input():
    for span in ("23:00-23:00", "2300-0700", "23:00-07:00-08:00", "ab:00-07:00", "25:00-07:00"):
        with pytest.raises(ValueError):
            parse_record(n(2), span)
    with pytest.raises(ValueError):
        parse_record(n(2), "23:00-07:00", -1)


def test_average_minutes():
    records = [parse_record(n(2), "23:30-07:15"), parse_record(n(3), "00:30-08:00")]
    assert average_minutes(records) == 458
    assert average_minutes(records[:1]) == 465
    with pytest.raises(ValueError):
        average_minutes([])


def test_sleep_debt_per_night_only_shortfall():
    records = [
        parse_record(n(2), "23:30-07:15"),
        parse_record(n(3), "00:30-08:00"),
        parse_record(n(4), "22:00-06:20"),
    ]
    assert sleep_debt(records) == 45
    assert sleep_debt(records, 7.5) == 0
    assert sleep_debt(records, 9) == 75 + 90 + 40
    assert sleep_debt([]) == 0


def test_bedtime_spread_across_midnight():
    records = [parse_record(n(2), "23:30-07:15"), parse_record(n(3), "00:30-08:00")]
    assert bedtime_spread(records) == 60
    records.append(parse_record(n(4), "21:45-06:00"))
    assert bedtime_spread(records) == 165


def test_bedtime_spread_small_inputs():
    assert bedtime_spread([]) == 0
    assert bedtime_spread([parse_record(n(2), "23:30-07:15")]) == 0


def week_records():
    return [
        parse_record(n(6), "22:00-06:00"),  # 480
        parse_record(n(2), "23:30-07:15"),  # 465
        parse_record(n(4), "23:00-06:00"),  # 420
        parse_record(n(3), "00:30-08:00"),  # 450
        parse_record(n(5), "23:01-06:00"),  # 419
        parse_record(n(7), "22:00-06:00"),  # 480
    ]


def test_longest_streak_boundary_at_min_hours():
    assert longest_streak(week_records()) == 3
    assert longest_streak(week_records(), 6.98) == 6


def test_longest_streak_other_threshold_and_empty():
    assert longest_streak(week_records(), 7.5) == 2
    assert longest_streak(week_records(), 10) == 0
    assert longest_streak([]) == 0


def test_longest_streak_gap_resets():
    records = [parse_record(n(2), "22:00-06:00"), parse_record(n(4), "22:00-06:00")]
    assert longest_streak(records) == 1


def test_weekly_average_groups_by_iso_week():
    records = [
        parse_record(n(8), "22:00-06:00"),
        parse_record(n(9), "23:00-06:00"),
        parse_record(n(2), "23:00-06:00"),
    ]
    assert weekly_average(records) == [("2026-W10", 450), ("2026-W11", 420)]


def test_weekly_average_year_boundary_order():
    records = [
        parse_record(date(2025, 12, 29), "23:00-06:00"),
        parse_record(date(2025, 12, 28), "22:00-06:00"),
    ]
    assert weekly_average(records) == [("2025-W52", 480), ("2026-W01", 420)]
    assert weekly_average([]) == []


def test_format_minutes():
    assert format_minutes(425) == "7h05m"
    assert format_minutes(0) == "0h00m"
    assert format_minutes(60) == "1h00m"
    assert format_minutes(59) == "0h59m"
    with pytest.raises(ValueError):
        format_minutes(-1)


def test_journal_add_and_duplicate():
    j = SleepJournal()
    r = j.add(n(2), "23:30-07:15")
    assert j.records == {n(2): r}
    with pytest.raises(ValueError):
        j.add(n(2), "22:00-06:00")
    assert j.records[n(2)].minutes == 465


def test_journal_bad_span_not_stored():
    j = SleepJournal()
    with pytest.raises(ValueError):
        j.add(n(2), "bad")
    assert j.records == {}


def test_journal_restless_nights_threshold():
    j = SleepJournal()
    j.add(n(4), "23:00-06:00", 3)
    j.add(n(2), "23:00-06:00", 5)
    j.add(n(3), "23:00-06:00", 2)
    assert j.restless_nights() == [n(2), n(4)]
    assert j.restless_nights(4) == [n(2)]


def test_journal_worst_nights_ties_by_date():
    j = SleepJournal()
    j.add(n(5), "23:00-06:00")
    j.add(n(2), "22:00-06:00")
    j.add(n(3), "23:00-06:00")
    j.add(n(4), "23:01-06:00")
    assert j.worst_nights(3) == [n(4), n(3), n(5)]
    assert j.worst_nights(0) == []


def test_journals_do_not_share_state():
    a, b = SleepJournal(), SleepJournal()
    a.add(n(2), "23:00-06:00")
    assert b.records == {}
