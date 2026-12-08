import pytest

from subject import Scorecard, frame_scores, parse_rolls, split_frames, total_score

CLASSIC = "X 7/ 9- X -8 8/ -6 X X X81"


def test_parse_symbols():
    assert parse_rolls("X 7/ 9-") == [10, 7, 3, 9, 0]


def test_parse_lowercase_and_separators():
    assert parse_rolls("x|5/|") == [10, 5, 5]


def test_parse_empty():
    assert parse_rolls("") == []
    assert parse_rolls("  ") == []


def test_parse_spare_errors():
    with pytest.raises(ValueError):
        parse_rolls("/")
    with pytest.raises(ValueError):
        parse_rolls("X/")


def test_parse_unknown_symbol():
    with pytest.raises(ValueError):
        parse_rolls("5?")


def test_split_frames_basic():
    assert split_frames([10, 7, 3, 9, 0, 4]) == [[10], [7, 3], [9, 0], [4]]


def test_split_frames_empty():
    assert split_frames([]) == []


def test_split_frames_tenth_holds_three():
    rolls = [0] * 18 + [10, 8, 1]
    frames = split_frames(rolls)
    assert len(frames) == 10
    assert frames[-1] == [10, 8, 1]


def test_split_rejects_bad_pins():
    with pytest.raises(ValueError):
        split_frames([11])
    with pytest.raises(ValueError):
        split_frames([-1])
    with pytest.raises(ValueError):
        split_frames([6, 5])


def test_split_frame_exactly_ten_is_allowed():
    assert split_frames([6, 4]) == [[6, 4]]


def test_tenth_frame_rules():
    with pytest.raises(ValueError):
        split_frames([0] * 18 + [3, 4, 5])
    with pytest.raises(ValueError):
        split_frames([0] * 18 + [10, 6, 5])
    with pytest.raises(ValueError):
        split_frames([0] * 18 + [6, 5])
    with pytest.raises(ValueError):
        split_frames([0] * 18 + [10, 10, 10, 10])
    assert split_frames([0] * 18 + [10, 6, 4])[-1] == [10, 6, 4]
    assert split_frames([0] * 18 + [10, 10, 10])[-1] == [10, 10, 10]


def test_classic_game():
    assert total_score(parse_rolls(CLASSIC)) == 167
    assert frame_scores(parse_rolls(CLASSIC)) == [20, 39, 48, 66, 74, 84, 90, 120, 148, 167]


def test_perfect_game():
    assert total_score([10] * 12) == 300


def test_all_spares():
    assert total_score([5] * 21) == 150


def test_gutter_and_nines():
    assert total_score([0] * 20) == 0
    assert total_score([9, 0] * 10) == 90


def test_pending_bonus_frames_not_scored():
    assert frame_scores([10]) == []
    assert frame_scores([10, 3]) == []
    assert frame_scores([10, 3, 4]) == [17, 24]
    assert frame_scores([4, 6]) == []
    assert frame_scores([4, 6, 2]) == [12]
    assert frame_scores([4]) == []


def test_total_score_empty():
    assert total_score([]) == 0


def test_scorecard_roll_counts_and_frames():
    card = Scorecard("ana")
    assert card.current_frame() == 1
    assert card.roll(10) == 1
    assert card.current_frame() == 2
    card.roll(3)
    assert card.current_frame() == 2
    card.roll(4)
    assert card.current_frame() == 3
    assert card.score() == 24


def test_scorecard_rejects_illegal_roll_without_change():
    card = Scorecard("ben")
    card.roll(7)
    with pytest.raises(ValueError):
        card.roll(4)
    assert card.rolls == [7]


def test_scorecard_completion_open_tenth():
    card = Scorecard("cy")
    for _ in range(9):
        card.roll(10)
    assert card.current_frame() == 10
    card.roll(3)
    assert not card.is_complete()
    card.roll(4)
    assert card.is_complete()
    assert card.current_frame() is None
    with pytest.raises(ValueError):
        card.roll(1)


def test_scorecard_marked_tenth_needs_fill_ball():
    card = Scorecard("di")
    for _ in range(18):
        card.roll(0)
    card.roll(5)
    card.roll(5)
    assert not card.is_complete()
    assert card.current_frame() == 10
    card.roll(7)
    assert card.is_complete()
    assert card.score() == 17


def test_scorecards_do_not_share_rolls():
    first = Scorecard("a")
    second = Scorecard("b")
    first.roll(5)
    assert second.rolls == []
