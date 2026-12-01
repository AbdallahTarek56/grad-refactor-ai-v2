import pytest

from subject import CATEGORIES, ScoreSheet, best_category, check_dice, normalize_category, score


def test_normalize_category():
    assert normalize_category("Full House") == "full_house"
    assert normalize_category(" full-house ") == "full_house"
    assert normalize_category("SIXES") == "sixes"
    with pytest.raises(KeyError):
        normalize_category("bonus")


def test_check_dice():
    check_dice([1, 2, 3, 4, 6])
    for dice in ([1, 2, 3, 4], [1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 4], [1, 2, 3, 4, 7]):
        with pytest.raises(ValueError):
            check_dice(dice)


def test_upper_categories():
    dice = [3, 3, 3, 5, 6]
    assert score(dice, "threes") == 9
    assert score(dice, "sixes") == 6
    assert score(dice, "ones") == 0
    assert score(dice, "fives") == 5


def test_three_and_four_of_a_kind():
    assert score([3, 3, 3, 5, 6], "three_of_a_kind") == 20
    assert score([3, 3, 5, 5, 6], "three_of_a_kind") == 0
    assert score([2, 2, 2, 2, 6], "four_of_a_kind") == 14
    assert score([2, 2, 2, 6, 6], "four_of_a_kind") == 0
    assert score([2, 2, 2, 6, 6], "three_of_a_kind") == 18


def test_yahtzee_counts_as_kinds():
    assert score([4] * 5, "four_of_a_kind") == 20
    assert score([4] * 5, "three_of_a_kind") == 20


def test_full_house():
    assert score([2, 2, 3, 3, 3], "full_house") == 25
    assert score([2, 2, 2, 2, 3], "full_house") == 0
    assert score([5] * 5, "full_house") == 0


def test_small_straight():
    assert score([1, 2, 3, 4, 6], "small_straight") == 30
    assert score([3, 4, 5, 6, 6], "small_straight") == 30
    assert score([6, 5, 2, 4, 3], "small_straight") == 30
    assert score([1, 2, 3, 5, 6], "small_straight") == 0


def test_large_straight():
    assert score([2, 3, 4, 5, 6], "large_straight") == 40
    assert score([5, 4, 3, 2, 1], "large_straight") == 40
    assert score([1, 2, 3, 4, 6], "large_straight") == 0
    assert score([2, 3, 4, 5, 6], "small_straight") == 30


def test_yahtzee_and_chance():
    assert score([6] * 5, "Yahtzee") == 50
    assert score([6, 6, 6, 6, 5], "yahtzee") == 0
    assert score([1, 3, 4, 5, 6], "chance") == 19


def test_score_errors():
    with pytest.raises(ValueError):
        score([1, 2, 3], "chance")
    with pytest.raises(KeyError):
        score([1, 2, 3, 4, 5], "pairs")


def test_best_category():
    assert best_category([6] * 5) == "yahtzee"
    assert best_category([1, 2, 3, 4, 5]) == "large_straight"
    assert best_category([1, 1, 2, 2, 2]) == "full_house"


def test_best_category_ties_and_used():
    assert best_category([6] * 5, {"yahtzee"}) == "sixes"
    assert best_category([1] * 5, {"yahtzee"}) == "ones"
    assert best_category([1, 2, 3, 4, 5], {"large_straight"}) == "small_straight"


def test_best_category_none_left():
    with pytest.raises(ValueError):
        best_category([1, 2, 3, 4, 5], set(CATEGORIES))


def test_upper_bonus_at_63():
    sheet = ScoreSheet()
    for face, name in enumerate(["ones", "twos", "threes", "fours", "fives", "sixes"], 1):
        other = 1 if face != 1 else 2
        sheet.record(name, [face, face, face, other, other])
    assert sheet.upper_total() == 63
    assert sheet.upper_bonus() == 35
    assert sheet.total() == 98


def test_upper_bonus_missed_at_62():
    sheet = ScoreSheet()
    sheet.record("ones", [1, 1, 2, 3, 4])
    for face, name in enumerate(["twos", "threes", "fours", "fives", "sixes"], 2):
        sheet.record(name, [face, face, face, 1, 1])
    assert sheet.upper_total() == 62
    assert sheet.upper_bonus() == 0
    assert sheet.total() == 62


def test_extra_yahtzee_bonus():
    sheet = ScoreSheet()
    assert sheet.record("yahtzee", [4] * 5) == 50
    assert sheet.record("fours", [4] * 5) == 20
    assert sheet.yahtzee_bonus == 100
    assert sheet.record("chance", [4] * 5) == 20
    assert sheet.yahtzee_bonus == 200
    assert sheet.total() == 290


def test_no_bonus_when_yahtzee_box_zero():
    sheet = ScoreSheet()
    assert sheet.record("yahtzee", [1, 2, 3, 4, 5]) == 0
    sheet.record("chance", [3] * 5)
    assert sheet.yahtzee_bonus == 0
    assert sheet.total() == 15


def test_record_twice_rejected():
    sheet = ScoreSheet()
    sheet.record("Chance", [1, 2, 3, 4, 5])
    with pytest.raises(ValueError):
        sheet.record("chance", [6] * 5)
    assert sheet.boxes == {"chance": 15}


def test_remaining_order():
    sheet = ScoreSheet()
    assert sheet.remaining() == CATEGORIES
    sheet.record("twos", [2, 2, 1, 1, 1])
    sheet.record("chance", [2, 2, 1, 1, 1])
    assert sheet.remaining()[:2] == ["ones", "threes"]
    assert len(sheet.remaining()) == 11
    assert "chance" not in sheet.remaining()


def test_sheets_do_not_share_boxes():
    first = ScoreSheet()
    second = ScoreSheet()
    first.record("ones", [1, 1, 1, 1, 2])
    assert second.boxes == {}
