import pytest

from subject import (
    HikeLog,
    elevation_extremes,
    gain_loss,
    grade_pct,
    km_splits,
    naismith_minutes,
    parse_track,
    steepest_climb,
)

TRACK = [(0.0, 100), (0.5, 120), (1.0, 118), (1.5, 160), (2.0, 160), (2.5, 140), (3.0, 150)]


def test_parse_track_skips_comments_and_blanks():
    text = "# km,elev\n0, 100\n\n  0.5 , 120\n0.5,121\n"
    assert parse_track(text) == [(0.0, 100.0), (0.5, 120.0), (0.5, 121.0)]
    assert parse_track("") == []


def test_parse_track_rejects_backwards_distance():
    with pytest.raises(ValueError, match="line 3"):
        parse_track("0,100\n1,110\n0.9,120")


def test_parse_track_malformed_lines():
    for text in ("1;100", "a,b", "1,2,3"):
        with pytest.raises(ValueError, match="line 1"):
            parse_track(text)


def test_gain_loss_every_change():
    assert gain_loss(TRACK) == (72.0, 22.0)


def test_gain_loss_threshold_filters_noise():
    assert gain_loss(TRACK, 3) == (70.0, 20.0)
    assert gain_loss(TRACK, 2) == (72.0, 22.0)
    assert gain_loss(TRACK, 2.01) == (70.0, 20.0)


def test_gain_loss_reference_accumulates_small_steps():
    creeping = [(0, 100), (0.1, 102), (0.2, 104), (0.3, 103)]
    assert gain_loss(creeping, 3) == (4.0, 0.0)


def test_gain_loss_small_inputs():
    assert gain_loss([]) == (0.0, 0.0)
    assert gain_loss([(0, 100)]) == (0.0, 0.0)


def test_grade_pct():
    assert grade_pct(20, 0.5) == 4.0
    assert grade_pct(-20, 0.5) == -4.0
    assert grade_pct(5, 0.03) == 16.7
    assert grade_pct(0.5, 20) == 0.0
    with pytest.raises(ValueError):
        grade_pct(10, 0)


def test_steepest_climb():
    assert steepest_climb(TRACK) == (1.0, 1.5, 8.4)


def test_steepest_climb_skips_vertical_and_ties_first():
    assert steepest_climb([(0, 100), (0, 150), (1, 160)]) == (0, 1, 1.0)
    assert steepest_climb([(0, 100), (1, 110), (2, 120)]) == (0, 1, 1.0)


def test_steepest_climb_none():
    assert steepest_climb([(0, 200), (1, 150), (2, 150)]) is None
    assert steepest_climb([]) is None


def test_naismith_minutes():
    assert naismith_minutes(10, 600) == 180
    assert naismith_minutes(10, 0) == 120
    assert naismith_minutes(5, 0) == 60
    assert naismith_minutes(2.5, 50, pace_kmh=4) == 43


def test_naismith_errors():
    for args in ((1, 0, 0), (-1, 0, 5), (1, -1, 5)):
        with pytest.raises(ValueError):
            naismith_minutes(*args)


def test_km_splits():
    assert km_splits(TRACK) == [(0, 20.0, 2.0), (1, 42.0, 0.0), (2, 10.0, 20.0)]
    assert km_splits([(0, 100), (0.5, 110), (3.2, 90)]) == [(0, 10.0, 20.0)]
    assert km_splits([(0, 100)]) == []


def test_elevation_extremes():
    assert elevation_extremes(TRACK) == ((1.5, 160), (0.0, 100))
    assert elevation_extremes([(0, 50), (1, 40), (2, 40)]) == ((0, 50), (1, 40))
    with pytest.raises(ValueError):
        elevation_extremes([])


def test_hike_log_add_and_length():
    log = HikeLog()
    assert log.add("Ridge", TRACK) == 3.0
    assert log.add("  Lake ", [(0, 200), (4.25, 230)]) == 4.25
    assert log.add("Peak", [(1, 500)]) == 0.0
    assert sorted(log.hikes) == ["Lake", "Peak", "Ridge"]


def test_hike_log_rejects_bad_names():
    log = HikeLog()
    log.add("Ridge", TRACK)
    with pytest.raises(ValueError):
        log.add("Ridge ", TRACK)
    with pytest.raises(ValueError):
        log.add("   ", TRACK)
    with pytest.raises(KeyError):
        log.length_km("Lake")


def test_hike_log_totals_use_threshold():
    log = HikeLog()
    log.add("Ridge", TRACK)
    log.add("Lake", [(0, 200), (4.25, 230)])
    assert log.totals() == (7.25, 100.0, 20.0)
    zero = HikeLog(threshold=0)
    zero.add("Ridge", TRACK)
    assert zero.totals() == (3.0, 72.0, 22.0)


def test_hike_log_hardest():
    log = HikeLog()
    log.add("Ridge", TRACK)
    log.add("Lake", [(0, 200), (4.25, 230)])
    log.add("Alpha", TRACK)
    assert log.hardest() == [("Lake", 54), ("Alpha", 43), ("Ridge", 43)]
    assert log.hardest(1) == [("Lake", 54)]
    assert HikeLog().hardest() == []


def test_hike_logs_do_not_share_state():
    a, b = HikeLog(), HikeLog()
    a.add("Ridge", TRACK)
    assert b.hikes == {}
    assert b.totals() == (0.0, 0.0, 0.0)
