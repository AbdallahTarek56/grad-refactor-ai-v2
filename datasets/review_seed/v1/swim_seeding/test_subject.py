import pytest

from subject import (
    Entry,
    MeetEvent,
    format_hundredths,
    heat_sizes,
    lane_order,
    parse_seed_time,
    seed_heats,
    seed_key,
)


def test_parse_seed_time_forms():
    assert parse_seed_time("1:02.35") == 6235
    assert parse_seed_time("58.1") == 5810
    assert parse_seed_time("58") == 5800
    assert parse_seed_time(" 0:59.99 ") == 5999
    assert parse_seed_time("75.5") == 7550


def test_parse_no_time():
    assert parse_seed_time("nt") is None
    assert parse_seed_time("NT") is None


def test_parse_seed_time_errors():
    for text in ("1:60.00", "59.999", "abc", "x:30", "1:2a", "", "5.a"):
        with pytest.raises(ValueError):
            parse_seed_time(text)


def test_parse_seconds_59_with_minutes_ok():
    assert parse_seed_time("1:59.00") == 11900


def test_format_hundredths():
    assert format_hundredths(6235) == "1:02.35"
    assert format_hundredths(5810) == "58.10"
    assert format_hundredths(6000) == "1:00.00"
    assert format_hundredths(5999) == "59.99"
    assert format_hundredths(5) == "0.05"
    assert format_hundredths(None) == "NT"


def test_lane_order():
    assert lane_order(8) == [4, 5, 3, 6, 2, 7, 1, 8]
    assert lane_order(5) == [3, 4, 2, 5, 1]
    assert lane_order(6) == [3, 4, 2, 5, 1, 6]
    assert lane_order(10) == [5, 6, 4, 7, 3, 8, 2, 9, 1, 10]
    assert lane_order(1) == [1]


def test_lane_order_error():
    with pytest.raises(ValueError):
        lane_order(0)


def test_seed_key_orders_nt_last_and_names():
    entries = [Entry("bob", "X", 3000), Entry("Al", "Y", 3000), Entry("Cy", "Z", None),
               Entry("Di", "Z", 2999)]
    assert [e.name for e in sorted(entries, key=seed_key)] == ["Di", "Al", "bob", "Cy"]


def test_heat_sizes_full_heats():
    assert heat_sizes(8, 4) == [4, 4]
    assert heat_sizes(4, 4) == [4]
    assert heat_sizes(0, 4) == []


def test_heat_sizes_first_heat_topped_up():
    assert heat_sizes(10, 4) == [3, 3, 4]
    assert heat_sizes(9, 4) == [3, 2, 4]
    assert heat_sizes(13, 6) == [3, 4, 6]
    assert heat_sizes(11, 4) == [3, 4, 4]


def test_heat_sizes_single_short_heat_untouched():
    assert heat_sizes(2, 4) == [2]


def test_heat_sizes_custom_minimum_and_narrow_pool():
    assert heat_sizes(9, 4, min_first_heat=1) == [1, 4, 4]
    assert heat_sizes(3, 2) == [2, 1]
    with pytest.raises(ValueError):
        heat_sizes(3, 0)


def test_seed_heats_fastest_last():
    entries = [
        Entry("A", "t", 3000), Entry("B", "t", 3100), Entry("C", "t", 2900),
        Entry("D", "t", None), Entry("E", "t", 3000), Entry("F", "t", 3200),
    ]
    assert seed_heats(entries, 4) == [
        {2: "B", 3: "F", 1: "D"},
        {2: "C", 3: "A", 1: "E"},
    ]
    assert entries[0].name == "A"


def test_seed_heats_single_heat_centre_lanes():
    entries = [Entry("slow", "t", 4000), Entry("fast", "t", 3000), Entry("mid", "t", 3500)]
    assert seed_heats(entries, 8) == [{4: "fast", 5: "mid", 3: "slow"}]


def test_seed_heats_empty():
    assert seed_heats([], 8) == []


def test_meet_event_add_and_duplicates():
    event = MeetEvent("100 free", lanes=4)
    entry = event.add(" Ann ", "Sharks", "1:02.35")
    assert entry == Entry("Ann", "Sharks", 6235)
    with pytest.raises(ValueError):
        event.add("ann", "Rays", "1:00.00")
    with pytest.raises(ValueError):
        event.add("Bea", "Rays", "1:99")
    assert len(event.entries) == 1


def test_meet_event_withdraw():
    event = MeetEvent("50 back")
    event.add("Ann", "Sharks", "NT")
    assert event.withdraw("ANN") is True
    assert event.withdraw("Ann") is False
    assert event.entries == {}


def test_team_counts_sorted():
    event = MeetEvent("50 fly")
    event.add("A", "Rays", "30.00")
    event.add("B", "Eels", "31.00")
    event.add("C", "Rays", "NT")
    assert list(event.team_counts().items()) == [("Eels", 1), ("Rays", 2)]


def test_meet_event_heats():
    event = MeetEvent("100 breast", lanes=3)
    for name, seed in (("A", "1:10.00"), ("B", "1:05.00"), ("C", "NT"), ("D", "1:20.00")):
        event.add(name, "T", seed)
    assert event.heats() == [{2: "A", 3: "D", 1: "C"}, {2: "B"}]
    event.withdraw("C")
    assert event.heats() == [{2: "B", 3: "A", 1: "D"}]


def test_events_do_not_share_entries():
    first = MeetEvent("a")
    second = MeetEvent("b")
    first.add("Ann", "T", "NT")
    assert second.entries == {}
