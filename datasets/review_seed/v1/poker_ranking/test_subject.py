import pytest

from subject import (
    HandRank,
    category_counts,
    compare,
    describe,
    evaluate,
    parse_hand,
    straight_high,
    winners,
)


def rank(text):
    return evaluate(parse_hand(text))


def test_parse_hand():
    assert parse_hand("AS KD 10h 9c 2d") == [(14, "S"), (13, "D"), (10, "H"), (9, "C"), (2, "D")]
    assert parse_hand("ts jh qd kc ac")[0] == (10, "S")


def test_parse_hand_errors():
    for text in ("AS KD QH JC", "AS KD QH JC TS 9S", "1S KD QH JC TS", "AX KD QH JC TS",
                 "AS as QH JC TS", ""):
        with pytest.raises(ValueError):
            parse_hand(text)


def test_straight_high():
    assert straight_high([14, 2, 3, 4, 5]) == 5
    assert straight_high([10, 11, 12, 13, 14]) == 14
    assert straight_high([6, 2, 3, 4, 5]) == 6
    assert straight_high([2, 3, 4, 5, 7]) is None
    assert straight_high([9, 9, 10, 11, 12]) is None
    assert straight_high([11, 12, 13, 14, 2]) is None


def test_straight_flush_and_royal():
    assert describe("AS KS QS JS TS") == "Royal Flush"
    assert describe("9H 8H 7H 6H 5H") == "Straight Flush"
    assert rank("5D 4D 3D 2D AD") == HandRank(8, (5,))
    assert describe("5D 4D 3D 2D AD") == "Straight Flush"


def test_four_and_full_house():
    assert rank("9C 9D 9H 9S 2D") == HandRank(7, (9, 2))
    assert rank("2C KD KH 2S KC") == HandRank(6, (13, 2))
    assert describe("KC KD KH 2S 2D") == "Full House"


def test_flush_and_straight():
    assert rank("2C 7C 9C JC KC") == HandRank(5, (13, 11, 9, 7, 2))
    assert rank("5S 4D 3H 2C AD") == HandRank(4, (5,))
    assert rank("TS JD QH KC AD") == HandRank(4, (14,))


def test_trips_two_pair_pair_high():
    assert rank("7C 7D 7H KS 2D") == HandRank(3, (7, 13, 2))
    assert rank("9C 9D 4H 4S AD") == HandRank(2, (9, 4, 14))
    assert rank("JC JD 4H 3S 2D") == HandRank(1, (11, 4, 3, 2))
    assert rank("AC KD 9H 5S 3D") == HandRank(0, (14, 13, 9, 5, 3))
    assert describe("AC KD 9H 5S 3D") == "High Card"


def test_category_order():
    hands = ["AC KD 9H 5S 3D", "JC JD 4H 3S 2D", "9C 9D 4H 4S AD", "7C 7D 7H KS 2D",
             "5S 4D 3H 2C AD", "2C 7C 9C JC KC", "KC KD KH 2S 2D", "9C 9D 9H 9S 2D",
             "9H 8H 7H 6H 5H"]
    ranks = [rank(h) for h in hands]
    assert ranks == sorted(ranks)
    assert [r.category for r in ranks] == list(range(9))


def test_compare_categories_and_order():
    assert compare("2C 7C 9C JC KC", "TS JD QH KC AD") == 1
    assert compare("TS JD QH KC AD", "2C 7C 9C JC KC") == -1


def test_compare_wheel_is_lowest_straight():
    assert compare("5S 4D 3H 2C AD", "6S 5D 4H 3C 2D") == -1


def test_compare_kickers():
    assert compare("9C 9D 4H 4S AD", "9H 9S 4C 4D KD") == 1
    assert compare("JC JD 4H 3S 2D", "JH JS 4C 3D 2C") == 0
    assert compare("JC JD 5H 3S 2D", "JH JS 4C 3D 2C") == 1


def test_compare_full_houses_by_trips_first():
    assert compare("3C 3D 3H AS AD", "2C 2D 2H KS KD") == 1


def test_compare_split_pot():
    assert compare("AC KD 9H 5S 3D", "AD KC 9S 5H 3C") == 0


def test_winners_single():
    hands = {"ann": "AC AD 9H 5S 3D", "bob": "KC KD 9S 5H 3C", "cy": "2C 7C 9C JC QC"}
    assert winners(hands) == ["cy"]


def test_winners_split_sorted():
    hands = {"zed": "AC KD 9H 5S 3D", "amy": "AD KC 9S 5H 3C", "bo": "QC JD 8H 4S 2D"}
    assert winners(hands) == ["amy", "zed"]


def test_winners_errors():
    with pytest.raises(ValueError):
        winners({})
    with pytest.raises(ValueError):
        winners({"a": "AC KD 9H 5S 3D", "b": "AC QD 8H 4S 2D"})


def test_category_counts():
    hands = ["AS KS QS JS TS", "9H 8H 7H 6H 5H", "JC JD 4H 3S 2D", "QC QD 5H 3S 2D",
             "AC KD 9H 5S 3D"]
    assert list(category_counts(hands).items()) == [
        ("Royal Flush", 1),
        ("Straight Flush", 1),
        ("One Pair", 2),
        ("High Card", 1),
    ]
    assert category_counts([]) == {}


def test_handrank_name():
    assert HandRank(8, (13,)).name == "Straight Flush"
    assert HandRank(8, (14,)).name == "Royal Flush"
    assert HandRank(2, (9, 4, 14)).name == "Two Pair"
