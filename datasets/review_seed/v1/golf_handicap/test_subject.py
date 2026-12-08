import pytest

from subject import (
    Golfer,
    adjusted_gross,
    course_handicap,
    lowest_count,
    round_half_up,
    score_differential,
    strokes_on_hole,
)


def test_round_half_up():
    assert round_half_up(2.5) == 3.0
    assert round_half_up(3.5) == 4.0
    assert round_half_up(2.4999) == 2.0
    assert round_half_up(-2.5) == -3.0
    assert round_half_up(2.45, 1) == 2.5
    assert round_half_up(2.44, 1) == 2.4


def test_lowest_count_small_record():
    assert lowest_count(3) == (1, -2.0)
    assert lowest_count(4) == (1, -1.0)
    assert lowest_count(5) == (1, 0.0)
    assert lowest_count(6) == (2, -1.0)


def test_lowest_count_band_edges():
    expected = {7: 2, 8: 2, 9: 3, 11: 3, 12: 4, 14: 4, 15: 5, 16: 5,
                17: 6, 18: 6, 19: 7, 20: 8, 40: 8}
    for rounds, count in expected.items():
        assert lowest_count(rounds) == (count, 0.0), rounds


def test_lowest_count_too_few():
    with pytest.raises(ValueError):
        lowest_count(2)


def test_score_differential():
    assert score_differential(85, 72.0, 113) == 13.0
    assert score_differential(85, 71.3, 130) == 11.9
    assert score_differential(85, 72.0, 113, 1) == 12.0
    assert score_differential(70, 72.0, 113) == -2.0


def test_score_differential_slope_bounds():
    assert score_differential(80, 70.0, 55) == 20.5
    assert score_differential(80, 70.0, 155) == 7.3
    with pytest.raises(ValueError):
        score_differential(80, 70.0, 54)
    with pytest.raises(ValueError):
        score_differential(80, 70.0, 156)


def test_course_handicap():
    assert course_handicap(12.0, 113, 72.0, 72) == 12
    assert course_handicap(10.4, 125, 71.2, 72) == 11
    assert course_handicap(2.5, 113, 72.0, 72) == 3
    assert course_handicap(10.0, 113, 70.0, 72) == 8


def test_strokes_on_hole():
    assert strokes_on_hole(20, 1) == 2
    assert strokes_on_hole(20, 2) == 2
    assert strokes_on_hole(20, 3) == 1
    assert strokes_on_hole(18, 18) == 1
    assert strokes_on_hole(17, 17) == 1
    assert strokes_on_hole(17, 18) == 0
    assert strokes_on_hole(0, 1) == 0


def test_strokes_on_hole_errors():
    with pytest.raises(ValueError):
        strokes_on_hole(-1, 1)
    with pytest.raises(ValueError):
        strokes_on_hole(5, 0)
    with pytest.raises(ValueError):
        strokes_on_hole(5, 19)


def test_adjusted_gross_caps_at_net_double_bogey():
    assert adjusted_gross([9, 4, 5], [4, 4, 3], [1, 2, 18], 1) == 16
    assert adjusted_gross([7, 6], [4, 4], [1, 2], 1) == 13
    assert adjusted_gross([], [], [], 10) == 0


def test_adjusted_gross_length_mismatch():
    with pytest.raises(ValueError):
        adjusted_gross([4, 4], [4], [1, 2], 0)


def test_index_needs_three_rounds():
    golfer = Golfer("ann")
    assert golfer.handicap_index() is None
    golfer.add_round(85, 72.0, 113)
    golfer.add_round(87, 72.0, 113)
    assert golfer.handicap_index() is None


def test_index_three_and_four_rounds():
    golfer = Golfer("ann")
    assert golfer.add_round(85, 72.0, 113) == 13.0
    golfer.add_round(87, 72.0, 113)
    golfer.add_round(82, 72.0, 113)
    assert golfer.differentials == [13.0, 15.0, 10.0]
    assert golfer.handicap_index() == 8.0
    golfer.add_round(90, 72.0, 113)
    assert golfer.handicap_index() == 9.0


def test_index_six_rounds_averages_two():
    golfer = Golfer("bo", [15.0, 11.0, 14.0, 10.0, 13.0, 12.0])
    assert golfer.handicap_index() == 9.5


def test_index_uses_newest_twenty():
    golfer = Golfer("cy", [0.0] + [10.0] * 20)
    assert golfer.handicap_index() == 10.0


def test_index_twenty_uses_lowest_eight():
    golfer = Golfer("di", [float(n) for n in range(1, 21)])
    assert golfer.handicap_index() == 4.5


def test_index_capped():
    assert Golfer("ed", [60.0, 60.0, 60.0]).handicap_index() == 54.0
    assert Golfer("fa", [56.0, 56.0, 56.0]).handicap_index() == 54.0


def test_net_score():
    golfer = Golfer("gu", [10.0, 12.0, 14.0])
    assert golfer.net_score(90, 113, 72.0, 72) == 82
    assert Golfer("new").net_score(90, 113, 72.0, 72) is None


def test_golfers_do_not_share_rounds():
    first = Golfer("a")
    second = Golfer("b")
    first.add_round(80, 72.0, 113)
    assert second.differentials == []
