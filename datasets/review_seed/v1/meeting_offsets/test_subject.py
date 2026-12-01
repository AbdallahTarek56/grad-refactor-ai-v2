from datetime import date, datetime, time

import pytest

from subject import (
    Participant,
    best_slot,
    common_slots,
    format_offset,
    is_available,
    local_agenda,
    local_time,
    overlap_minutes,
    parse_offset,
)

WED = date(2026, 3, 4)
MONA = Participant("Mona", 120)
RAY = Participant("Ray", -300)
ANU = Participant("Anu", 330)


def utc(hour, minute=0, day=4):
    return datetime(2026, 3, day, hour, minute)


def test_parse_offset_forms():
    assert parse_offset("UTC+05:30") == 330
    assert parse_offset(" utc-3 ") == -180
    assert parse_offset("UTC") == 0
    assert parse_offset("UTC+0") == 0


def test_parse_offset_range_inclusive():
    assert parse_offset("UTC+14") == 840
    assert parse_offset("UTC-12") == -720
    for bad in ("UTC+14:01", "UTC-12:30"):
        with pytest.raises(ValueError):
            parse_offset(bad)


def test_parse_offset_malformed():
    for bad in ("GMT+1", "UTC5", "UTC+", "UTC+5:60", "UTC+a", "UTC*2"):
        with pytest.raises(ValueError):
            parse_offset(bad)


def test_format_offset():
    assert format_offset(330) == "UTC+05:30"
    assert format_offset(-180) == "UTC-03:00"
    assert format_offset(0) == "UTC+00:00"
    assert format_offset(-30) == "UTC-00:30"


def test_local_time():
    assert local_time(utc(14), -300) == utc(9)
    assert local_time(utc(22), 330) == datetime(2026, 3, 5, 3, 30)


def test_is_available_start_boundary():
    assert is_available(MONA, utc(7), 60) is True
    assert is_available(MONA, utc(6, 59), 60) is False


def test_is_available_end_boundary():
    assert is_available(MONA, utc(14), 60) is True
    assert is_available(MONA, utc(14, 1), 60) is False


def test_is_available_weekend_uses_local_date():
    assert is_available(MONA, utc(10, day=7), 30) is False
    late = Participant("Late", -300, time(20), time(23))
    assert is_available(late, utc(1, day=7), 60) is True
    assert is_available(late, utc(1, day=8), 60) is False


def test_is_available_not_across_midnight():
    night = Participant("Night", 0, time(22), time(23, 59))
    assert is_available(night, utc(23, 30), 60) is False
    assert is_available(night, utc(22, 59), 60) is True


def test_common_slots_two_zones():
    assert common_slots([MONA, RAY], WED, 60) == [utc(14)]
    assert common_slots([MONA, RAY], WED, 30) == [utc(14), utc(14, 30)]
    assert common_slots([ANU, RAY], WED, 30) == []


def test_common_slots_step_and_count():
    slots = common_slots([MONA, ANU], WED, 60)
    assert slots[0] == utc(7)
    assert slots[-1] == utc(10, 30)
    assert len(slots) == 8
    assert common_slots([MONA, ANU], WED, 60, step=90) == [utc(7, 30), utc(9), utc(10, 30)]


def test_common_slots_no_required_people():
    loose = Participant("x", 0, time(0), time(23, 59), required=False)
    assert common_slots([loose], WED, 30, step=360) == [utc(0), utc(6), utc(12), utc(18)]


def test_common_slots_bad_arguments():
    with pytest.raises(ValueError):
        common_slots([MONA], WED, 30, step=0)
    with pytest.raises(ValueError):
        common_slots([MONA], WED, 0)


def test_best_slot_most_optional():
    jo = Participant("Jo", 60, time(10), time(12), required=False)
    li = Participant("Li", 0, time(10), time(18), required=False)
    assert best_slot([MONA, ANU, jo, li], WED, 60) == (utc(10), 2)


def test_best_slot_tie_earliest_and_none():
    jo = Participant("Jo", 60, time(10), time(12), required=False)
    assert best_slot([MONA, ANU, jo], WED, 60) == (utc(9), 1)
    assert best_slot([MONA, ANU], WED, 60) == (utc(7), 0)
    assert best_slot([ANU, RAY], WED, 60) is None


def test_local_agenda_sorted_by_local_time():
    assert local_agenda([ANU, MONA, RAY], utc(14)) == [
        "Ray: Wed 09:00 (UTC-05:00)",
        "Mona: Wed 16:00 (UTC+02:00)",
        "Anu: Wed 19:30 (UTC+05:30)",
    ]


def test_local_agenda_ties_by_name():
    people = [Participant("Zed", 60), Participant("Bea", 60)]
    assert local_agenda(people, utc(23)) == ["Bea: Thu 00:00 (UTC+01:00)", "Zed: Thu 00:00 (UTC+01:00)"]
    assert local_agenda([], utc(23)) == []


def test_overlap_minutes():
    assert overlap_minutes(MONA, RAY) == 60
    assert overlap_minutes(RAY, MONA) == 60
    assert overlap_minutes(MONA, ANU) == 270
    assert overlap_minutes(ANU, RAY) == 0
    assert overlap_minutes(MONA, MONA) == 480
