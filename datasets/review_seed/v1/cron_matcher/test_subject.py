import pytest

from subject import CronSpec, compress, parse_field, to_clock


def test_parse_field_star():
    assert parse_field("*", 0, 5) == frozenset(range(6))


def test_parse_field_star_step():
    assert parse_field("*/15", 0, 59) == frozenset({0, 15, 30, 45})


def test_parse_field_single_and_list():
    assert parse_field("5", 0, 59) == frozenset({5})
    assert parse_field("1, 3,5", 0, 59) == frozenset({1, 3, 5})


def test_parse_field_range_inclusive():
    assert parse_field("9-12", 0, 23) == frozenset({9, 10, 11, 12})
    assert parse_field("7-7", 0, 23) == frozenset({7})


def test_parse_field_range_step():
    assert parse_field("10-30/10", 0, 59) == frozenset({10, 20, 30})
    assert parse_field("1-10/4", 0, 59) == frozenset({1, 5, 9})


def test_parse_field_single_with_step_runs_to_high():
    assert parse_field("50/5", 0, 59) == frozenset({50, 55})


def test_parse_field_boundaries():
    assert parse_field("0", 0, 59) == frozenset({0})
    assert parse_field("59", 0, 59) == frozenset({59})
    with pytest.raises(ValueError):
        parse_field("60", 0, 59)
    assert parse_field("23", 0, 23) == frozenset({23})
    with pytest.raises(ValueError):
        parse_field("24", 0, 23)


def test_parse_field_step_limits():
    assert parse_field("*/60", 0, 59) == frozenset({0})
    with pytest.raises(ValueError):
        parse_field("*/61", 0, 59)
    with pytest.raises(ValueError):
        parse_field("*/0", 0, 59)


@pytest.mark.parametrize("bad", ["", " ", "1,,2", "5-3", "a", "-1", "1-", "*/x", "1.5"])
def test_parse_field_rejects(bad):
    with pytest.raises(ValueError):
        parse_field(bad, 0, 59)


def test_compress():
    assert compress({0, 1, 2, 5, 7, 8}) == "0-2,5,7-8"
    assert compress([3]) == "3"
    assert compress(set()) == ""
    assert compress([9, 4, 5, 4]) == "4-5,9"


def test_to_clock():
    assert to_clock(0) == "00:00"
    assert to_clock(61) == "01:01"
    assert to_clock(1439) == "23:59"
    assert to_clock(1440 + 600) == "10:00"
    with pytest.raises(ValueError):
        to_clock(-1)


def test_spec_parse_and_errors():
    spec = CronSpec.parse("  0,30   9-10 ")
    assert spec.minutes == frozenset({0, 30})
    assert spec.hours == frozenset({9, 10})
    with pytest.raises(ValueError):
        CronSpec.parse("0 9 *")
    with pytest.raises(ValueError):
        CronSpec.parse("0")
    with pytest.raises(ValueError):
        CronSpec.parse("0 24")


def test_matches():
    spec = CronSpec.parse("15 9")
    assert spec.matches(9 * 60 + 15) is True
    assert spec.matches(9 * 60 + 16) is False
    assert spec.matches(10 * 60 + 15) is False
    assert spec.matches(1440 + 9 * 60 + 15) is True


def test_matches_minute_hour_not_swapped():
    spec = CronSpec.parse("5 10")
    assert spec.matches(10 * 60 + 5) is True
    assert spec.matches(5 * 60 + 10) is False


def test_next_run_strictly_after():
    spec = CronSpec.parse("0,30 *")
    assert spec.next_run(0) == 30
    assert spec.next_run(29) == 30
    assert spec.next_run(30) == 60


def test_next_run_wraps_to_next_day():
    spec = CronSpec.parse("0 8")
    assert spec.next_run(8 * 60) == 1440 + 8 * 60
    assert spec.next_run(7 * 60 + 59) == 8 * 60


def test_runs_between_half_open():
    spec = CronSpec.parse("*/20 1")
    assert spec.runs_between(60, 120) == [60, 80, 100]
    assert spec.runs_between(61, 100) == [80]
    assert spec.runs_between(100, 100) == []
    assert spec.runs_between(120, 60) == []


def test_runs_between_week_limit():
    spec = CronSpec.parse("0 0")
    assert len(spec.runs_between(0, 10080)) == 7
    with pytest.raises(ValueError):
        spec.runs_between(0, 10081)


def test_runs_per_day_and_describe():
    spec = CronSpec.parse("0-4,30 9-17/4")
    assert spec.runs_per_day() == 18
    assert spec.describe() == "minutes 0-4,30 past hours 9,13,17"
