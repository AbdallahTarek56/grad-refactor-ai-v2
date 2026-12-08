import pytest

from subject import (
    PaceTracker,
    format_time,
    negative_split,
    pace_per_km,
    pace_per_mile,
    parse_time,
    split_table,
)


def test_parse_time_forms():
    assert parse_time("3:30:00") == 12600
    assert parse_time(" 45:10 ") == 2710
    assert parse_time("0:59") == 59
    assert parse_time("75:00") == 4500


def test_parse_time_field_limits():
    assert parse_time("1:59:59") == 7199
    with pytest.raises(ValueError):
        parse_time("1:60:00")
    with pytest.raises(ValueError):
        parse_time("10:60")


def test_parse_time_bad_shapes():
    for text in ("", "3600", "1:2:3:4", "a:10", "-1:30", "1:"):
        with pytest.raises(ValueError):
            parse_time(text)


def test_format_time():
    assert format_time(12600) == "3:30:00"
    assert format_time(3661) == "1:01:01"
    assert format_time(2710) == "45:10"
    assert format_time(0) == "0:00"


def test_format_time_rounding_boundary():
    assert format_time(3599.5) == "1:00:00"
    assert format_time(3599.4) == "59:59"
    assert format_time(59.5) == "1:00"
    with pytest.raises(ValueError):
        format_time(-1)


def test_pace_per_km():
    assert pace_per_km(12600, 42.195) == 298.6
    assert pace_per_km(3000, 10) == 300.0
    assert pace_per_km(10, 4) == 2.5
    with pytest.raises(ValueError):
        pace_per_km(100, 0)


def test_pace_per_mile():
    assert pace_per_mile(298.6) == 480.6
    assert pace_per_mile(300) == 482.8


def test_split_table_marathon():
    rows = split_table(12600)
    assert rows[:3] == [(5.0, 1493), (10.0, 2986), (15.0, 4479)]
    assert rows[-2:] == [(40.0, 11945), (42.195, 12600)]
    assert len(rows) == 9


def test_split_table_exact_multiple_not_duplicated():
    assert split_table(3000, 10.0, 2.5) == [(2.5, 750), (5.0, 1500), (7.5, 2250), (10.0, 3000)]


def test_split_table_every_longer_than_distance():
    assert split_table(1200, 5.0, 10.0) == [(5.0, 1200)]


def test_split_table_errors():
    with pytest.raises(ValueError):
        split_table(3000, 10.0, 0)
    with pytest.raises(ValueError):
        split_table(3000, 0, 1.0)


def test_negative_split():
    assert negative_split(12600, 120) == (6360.0, 6240.0)
    assert negative_split(12601, 0) == (6300.5, 6300.5)


def test_negative_split_errors():
    with pytest.raises(ValueError):
        negative_split(100, -1)
    with pytest.raises(ValueError):
        negative_split(100, 100)
    assert negative_split(100, 99) == (99.5, 0.5)


def test_tracker_empty():
    tracker = PaceTracker(12600)
    assert tracker.ahead_by() == 0.0
    assert tracker.projected_finish() is None
    assert tracker.last_split_pace() is None


def test_tracker_ahead():
    tracker = PaceTracker(12600)
    tracker.record(5, 1480)
    assert tracker.ahead_by() == 13.1
    assert tracker.projected_finish() == 12490
    assert tracker.last_split_pace() == 296.0


def test_tracker_behind_and_segment_pace():
    tracker = PaceTracker(12600)
    tracker.record(5, 1480)
    tracker.record(10, 3000)
    assert tracker.ahead_by() == -13.9
    assert tracker.projected_finish() == 12659
    assert tracker.last_split_pace() == 304.0


def test_tracker_record_order():
    tracker = PaceTracker(3000, 10.0)
    tracker.record(5, 1500)
    with pytest.raises(ValueError):
        tracker.record(5, 1600)
    with pytest.raises(ValueError):
        tracker.record(6, 1500)
    with pytest.raises(ValueError):
        tracker.record(10.5, 3200)
    tracker.record(10.0, 3100)
    assert tracker.checkpoints == [(5, 1500), (10.0, 3100)]


def test_tracker_rejects_zero_km_start():
    tracker = PaceTracker(3000, 10.0)
    with pytest.raises(ValueError):
        tracker.record(0, 10)
    with pytest.raises(ValueError):
        tracker.record(1, 0)


def test_tracker_constructor():
    with pytest.raises(ValueError):
        PaceTracker(0)
    with pytest.raises(ValueError):
        PaceTracker(100, 0)


def test_trackers_do_not_share_checkpoints():
    first = PaceTracker(12600)
    second = PaceTracker(12600)
    first.record(1, 300)
    assert second.checkpoints == []
