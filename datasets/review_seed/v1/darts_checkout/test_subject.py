import pytest

from subject import Leg, can_checkout, dart_score, parse_dart, suggest_checkout


def test_parse_dart_multipliers():
    assert parse_dart("t20") == (3, 20)
    assert parse_dart("D16") == (2, 16)
    assert parse_dart("S5") == (1, 5)
    assert parse_dart(" 5 ") == (1, 5)


def test_parse_dart_bull_and_miss():
    assert parse_dart("bull") == (2, 25)
    assert parse_dart("D25") == (2, 25)
    assert parse_dart("25") == (1, 25)
    assert parse_dart("Outer") == (1, 25)
    assert parse_dart("MISS") == (0, 0)
    assert parse_dart("0") == (0, 0)


def test_parse_dart_segment_bounds():
    assert parse_dart("T1") == (3, 1)
    assert parse_dart("20") == (1, 20)
    for text in ("T25", "D21", "S0", "X", "", "T"):
        with pytest.raises(ValueError):
            parse_dart(text)


def test_dart_score():
    assert dart_score("T20") == 60
    assert dart_score("BULL") == 50
    assert dart_score("25") == 25
    assert dart_score("d7") == 14
    assert dart_score("miss") == 0


def test_can_checkout_bounds():
    assert can_checkout(170) is True
    assert can_checkout(171) is False
    assert can_checkout(2) is True
    assert can_checkout(1) is False
    assert can_checkout(0) is False


def test_can_checkout_bogeys():
    for bogey in (159, 162, 163, 165, 166, 168, 169):
        assert can_checkout(bogey) is False
    assert can_checkout(167) is True
    assert can_checkout(160) is True


def test_suggest_one_dart():
    assert suggest_checkout(40) == ["D20"]
    assert suggest_checkout(36) == ["D18"]
    assert suggest_checkout(50) == ["BULL"]
    assert suggest_checkout(2) == ["D1"]


def test_suggest_two_darts():
    assert suggest_checkout(100) == ["T20", "D20"]
    assert suggest_checkout(41) == ["S1", "D20"]
    assert suggest_checkout(3) == ["S1", "D1"]
    assert suggest_checkout(110) == ["T20", "BULL"]


def test_suggest_three_darts():
    assert suggest_checkout(170) == ["T20", "T20", "BULL"]
    assert suggest_checkout(167) == ["T20", "T19", "BULL"]
    assert suggest_checkout(160) == ["T20", "T20", "D20"]
    assert suggest_checkout(99) == ["T19", "S2", "D20"]


def test_suggest_impossible():
    assert suggest_checkout(1) is None
    assert suggest_checkout(169) is None
    assert suggest_checkout(171) is None


def test_leg_scoring_visit():
    leg = Leg()
    assert leg.throw_visit(["T20", "T20", "T20"]) == 321
    assert leg.visits == [180]
    assert leg.darts_thrown == 3


def test_leg_bust_below_zero():
    leg = Leg(start=40)
    assert leg.throw_visit(["T20", "S1", "S1"]) == 40
    assert leg.visits == [0]
    assert leg.darts_thrown == 1


def test_leg_bust_on_one():
    leg = Leg(start=40)
    assert leg.throw_visit(["S20", "S19", "S1"]) == 40
    assert leg.darts_thrown == 2


def test_leg_bust_on_single_finish():
    leg = Leg(start=40)
    assert leg.throw_visit(["S20", "S20"]) == 40
    assert leg.finished is False


def test_leg_checkout_on_double():
    leg = Leg(start=40)
    assert leg.throw_visit(["S20", "D10"]) == 0
    assert leg.finished is True
    assert leg.visits == [40]
    assert leg.darts_thrown == 2
    with pytest.raises(ValueError):
        leg.throw_visit(["S1"])


def test_leg_bull_finish():
    leg = Leg(start=50)
    assert leg.throw_visit(["BULL"]) == 0
    assert leg.finished is True


def test_leg_dart_after_finish_rejected():
    leg = Leg(start=40)
    with pytest.raises(ValueError):
        leg.throw_visit(["D20", "S1"])
    assert leg.remaining == 40
    assert leg.visits == []
    assert leg.darts_thrown == 0
    assert leg.finished is False


def test_leg_visit_size_errors():
    leg = Leg()
    with pytest.raises(ValueError):
        leg.throw_visit([])
    with pytest.raises(ValueError):
        leg.throw_visit(["S1", "S1", "S1", "S1"])
    with pytest.raises(ValueError):
        Leg(start=1)


def test_leg_without_double_out():
    leg = Leg(start=40, double_out=False)
    assert leg.throw_visit(["S20", "S19"]) == 1
    assert leg.throw_visit(["S1"]) == 0
    assert leg.finished is True


def test_three_dart_average():
    leg = Leg()
    assert leg.three_dart_average() == 0.0
    leg.throw_visit(["T20", "T20", "T20"])
    leg.throw_visit(["S20", "S20", "S20"])
    assert leg.three_dart_average() == 120.0
    leg.throw_visit(["S1"])
    assert leg.three_dart_average() == 103.29


def test_average_counts_bust_darts():
    leg = Leg(start=60)
    leg.throw_visit(["S20", "S20"])
    leg.throw_visit(["T20"])
    assert leg.visits == [40, 0]
    assert leg.darts_thrown == 3
    assert leg.three_dart_average() == 40.0


def test_legs_do_not_share_visits():
    first = Leg()
    second = Leg()
    first.throw_visit(["T20"])
    assert second.visits == []
    assert second.remaining == 501
