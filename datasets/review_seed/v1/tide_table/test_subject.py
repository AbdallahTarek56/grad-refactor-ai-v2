from datetime import datetime

import pytest

from subject import (
    TideEvent,
    clean_events,
    daily_summary,
    find_extremes,
    interpolate,
    next_event,
    safe_windows,
    tidal_ranges,
)

HEIGHTS = [1.0, 2.0, 3.0, 3.2, 2.5, 1.2, 0.5, 0.4, 0.4, 1.0, 2.2, 3.0, 3.0, 2.0]


def h(hour, minute=0, day=1):
    return datetime(2026, 10, day, hour, minute)


def samples():
    data = [(h(i), height) for i, height in enumerate(HEIGHTS)]
    return list(reversed(data))


H1 = TideEvent("high", h(3), 3.2)
L1 = TideEvent("low", h(7), 0.4)
H2 = TideEvent("high", h(11), 3.0)


def test_interpolate_between_and_on_samples():
    assert interpolate(samples(), h(3, 30)) == 2.85
    assert interpolate(samples(), h(2, 20)) == 3.07
    assert interpolate(samples(), h(5)) == 1.2


def test_interpolate_edges():
    assert interpolate(samples(), h(0)) == 1.0
    assert interpolate(samples(), h(13)) == 2.0
    with pytest.raises(ValueError):
        interpolate(samples(), h(13, 1))
    with pytest.raises(ValueError):
        interpolate(samples(), datetime(2026, 9, 30, 23, 59))
    with pytest.raises(ValueError):
        interpolate([], h(1))


def test_find_extremes_with_plateaus():
    assert find_extremes(samples()) == [H1, L1, H2]


def test_find_extremes_small_inputs():
    assert find_extremes([]) == []
    assert find_extremes([(h(0), 1.0), (h(1), 2.0)]) == []
    assert find_extremes([(h(0), 1.0), (h(1), 2.0), (h(2), 1.5)]) == [TideEvent("high", h(1), 2.0)]


def test_find_extremes_flat_line_has_none():
    flat = [(h(i), 1.0) for i in range(5)]
    assert find_extremes(flat) == []


def test_find_extremes_low_at_flat_bottom_start():
    data = [(h(0), 2.0), (h(1), 0.5), (h(2), 0.5), (h(3), 1.0)]
    assert find_extremes(data) == [TideEvent("low", h(1), 0.5)]


def test_clean_events_removes_wiggles():
    wiggly = [H1, L1, TideEvent("high", h(8), 0.6), TideEvent("low", h(9), 0.3), H2]
    assert clean_events(wiggly) == [H1, TideEvent("low", h(9), 0.3), H2]


def test_clean_events_min_change_inclusive():
    low = TideEvent("low", h(1), 0.4)
    high = TideEvent("high", h(2), 0.7)
    assert clean_events([low, high]) == [low, high]
    assert clean_events([low, high], min_change=0.31) == [low]


def test_clean_events_same_kind_keeps_extreme():
    a = TideEvent("high", h(1), 3.0)
    b = TideEvent("high", h(2), 3.2)
    assert clean_events([b, a]) == [b]
    assert clean_events([a, b]) == [b]
    lo1, lo2 = TideEvent("low", h(1), 0.5), TideEvent("low", h(2), 0.6)
    assert clean_events([lo1, lo2]) == [lo1]
    assert clean_events([]) == []


def test_tidal_ranges():
    assert tidal_ranges([H1, L1, H2]) == [2.8, 2.6]
    assert tidal_ranges([H1]) == []
    assert tidal_ranges([]) == []


def test_next_event_strictly_after():
    events = [H2, L1, H1]
    assert next_event(events, h(3)) == L1
    assert next_event(events, h(2, 59)) == H1
    assert next_event(events, h(11)) is None


def test_next_event_by_kind():
    events = [H1, L1, H2]
    assert next_event(events, h(3), kind="high") == H2
    assert next_event(events, h(0), kind="low") == L1
    with pytest.raises(ValueError):
        next_event(events, h(0), kind="High")


def test_safe_windows_inclusive_height():
    assert safe_windows(samples(), 1.0) == [(h(0), h(0)), (h(6), h(9))]
    assert safe_windows(samples(), 0.4) == [(h(7), h(8))]
    assert safe_windows(samples(), 0.39) == []


def test_safe_windows_run_to_end():
    data = [(h(0), 2.0), (h(1), 0.5), (h(2), 0.6)]
    assert safe_windows(data, 1.0) == [(h(1), h(2))]
    assert safe_windows([], 1.0) == []


def test_daily_summary_counts():
    events = [H1, L1, H2, TideEvent("low", h(1, day=2), 0.2), TideEvent("low", h(13, day=2), 0.3)]
    assert daily_summary(events) == {"2026-10-01": (2, 1), "2026-10-02": (0, 2)}


def test_daily_summary_empty():
    assert daily_summary([]) == {}


def test_full_pipeline():
    events = clean_events(find_extremes(samples()))
    assert tidal_ranges(events) == [2.8, 2.6]
    assert next_event(events, h(8), "high") == H2


def test_samples_not_mutated():
    data = samples()
    find_extremes(data)
    safe_windows(data, 1.0)
    assert data[0] == (h(13), 2.0)
