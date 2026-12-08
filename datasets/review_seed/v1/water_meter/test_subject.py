from datetime import date, datetime, time

import pytest

from subject import (
    MeterLog,
    Reading,
    daily_usage,
    delta_liters,
    flow_rate_lph,
    intervals,
    night_leak_days,
    parse_reading,
    tiered_bill,
)


def at(day, hour, minute=0):
    return datetime(2026, 4, day, hour, minute)


def sample():
    return [
        Reading(at(1, 20), 1500),
        Reading(at(1, 0), 1000),
        Reading(at(1, 2), 1010),
        Reading(at(1, 3), 1013),
        Reading(at(1, 5), 1015),
        Reading(at(2, 2), 1600),
        Reading(at(2, 3), 1600),
        Reading(at(2, 5), 1601),
    ]


def test_parse_reading_ok():
    assert parse_reading("2026-04-01T06:00   123456") == Reading(at(1, 6), 123456)
    assert parse_reading("2026-04-01T06:00 999999").liters == 999999
    assert parse_reading("2026-04-01T06:00 0").liters == 0


def test_parse_reading_errors():
    for line in ("2026-04-01T06:00 1000000", "2026-04-01T06:00 -1", "2026-04-01T06:00 x", "123", "a b c"):
        with pytest.raises(ValueError):
            parse_reading(line)


def test_delta_plain_and_zero():
    assert delta_liters(100, 250) == 150
    assert delta_liters(5, 5) == 0


def test_delta_rollover_and_argument_order():
    assert delta_liters(999_900, 100) == 200
    assert delta_liters(999_999, 0) == 1
    assert delta_liters(250, 100) == 999_850
    assert delta_liters(900, 100, meter_max=1000) == 200


def test_delta_out_of_range():
    with pytest.raises(ValueError):
        delta_liters(1_000_000, 5)
    with pytest.raises(ValueError):
        delta_liters(5, -1)
    with pytest.raises(ValueError):
        delta_liters(5, 1000, meter_max=1000)


def test_intervals_sorted_by_time():
    result = intervals(sample())
    assert result[0] == (at(1, 0), at(1, 2), 10)
    assert result[3] == (at(1, 5), at(1, 20), 485)
    assert [i[2] for i in result] == [10, 3, 2, 485, 100, 0, 1]


def test_intervals_small_and_duplicate():
    assert intervals([]) == []
    assert intervals([Reading(at(1, 0), 5)]) == []
    with pytest.raises(ValueError):
        intervals([Reading(at(1, 0), 5), Reading(at(1, 0), 6)])


def test_flow_rate():
    assert flow_rate_lph(at(1, 0), at(1, 2), 10) == 5.0
    assert flow_rate_lph(at(1, 0), at(1, 0, 20), 1) == 3.0
    assert flow_rate_lph(at(1, 0), at(1, 0, 7), 1) == 8.57


def test_flow_rate_bad_span():
    with pytest.raises(ValueError):
        flow_rate_lph(at(1, 2), at(1, 2), 10)
    with pytest.raises(ValueError):
        flow_rate_lph(at(1, 3), at(1, 2), 10)


def test_daily_usage_by_start_date():
    assert daily_usage(sample()) == {date(2026, 4, 1): 600, date(2026, 4, 2): 1}
    assert daily_usage([]) == {}


def test_night_leak_default():
    assert night_leak_days(sample()) == [date(2026, 4, 1)]


def test_night_leak_rate_threshold_inclusive():
    assert night_leak_days(sample(), min_lph=1.01) == []
    assert night_leak_days(sample(), min_lph=0) == [date(2026, 4, 1), date(2026, 4, 2)]


def test_night_leak_window_edges_inclusive():
    assert night_leak_days(sample(), night_end=time(3, 0)) == [date(2026, 4, 1)]
    assert night_leak_days(sample(), night_start=time(3, 0)) == [date(2026, 4, 1)]
    assert night_leak_days(sample(), night_start=time(3, 1)) == []


def test_night_leak_ignores_overnight_interval():
    readings = [Reading(at(1, 23), 0), Reading(at(2, 4), 500)]
    assert night_leak_days(readings, night_start=time(0, 0), night_end=time(23, 59)) == []


def test_tiered_bill_tiers():
    assert tiered_bill(0) == 0.0
    assert tiered_bill(5500) == 8.25
    assert tiered_bill(10000) == 15.0
    assert tiered_bill(10400) == 16.1
    assert tiered_bill(30000) == 70.0
    assert tiered_bill(31000) == 74.0


def test_tiered_bill_custom_and_negative():
    assert tiered_bill(7000, [(5, 1.0), (None, 2.0)]) == 9.0
    assert tiered_bill(7000, [(5, 2.0), (None, 1.0)]) == 12.0
    assert tiered_bill(3000, [(5, 2.0), (None, 1.0)]) == 6.0
    with pytest.raises(ValueError):
        tiered_bill(-1)


def test_meter_log_add_and_total():
    log = MeterLog()
    assert log.add(Reading(at(1, 0), 999_990)) == 0
    assert log.add(Reading(at(1, 1), 10)) == 20
    assert log.add(Reading(at(1, 2), 15)) == 5
    assert log.total_liters == 25
    assert len(log.readings) == 3


def test_meter_log_rejects_out_of_order():
    log = MeterLog()
    log.add(Reading(at(1, 2), 10))
    with pytest.raises(ValueError):
        log.add(Reading(at(1, 2), 20))
    with pytest.raises(ValueError):
        log.add(Reading(at(1, 1), 20))
    assert log.total_liters == 0
    assert len(log.readings) == 1


def test_meter_log_busiest_interval():
    log = MeterLog()
    assert log.busiest_interval() is None
    log.add(Reading(at(1, 0), 0))
    assert log.busiest_interval() is None
    log.add(Reading(at(1, 1), 30))
    log.add(Reading(at(1, 2), 60))
    log.add(Reading(at(1, 3), 70))
    assert log.busiest_interval() == (at(1, 0), at(1, 1), 30)


def test_meter_logs_do_not_share_state():
    a, b = MeterLog(), MeterLog()
    a.add(Reading(at(1, 0), 0))
    a.add(Reading(at(1, 1), 30))
    assert b.readings == []
    assert b.total_liters == 0
