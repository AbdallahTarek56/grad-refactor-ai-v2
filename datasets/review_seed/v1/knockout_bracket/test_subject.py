import pytest

from subject import Bracket, Match, next_power_of_two, round_name, seed_order


def test_next_power_of_two():
    assert next_power_of_two(1) == 1
    assert next_power_of_two(2) == 2
    assert next_power_of_two(5) == 8
    assert next_power_of_two(8) == 8
    assert next_power_of_two(9) == 16


def test_next_power_of_two_rejects_zero():
    with pytest.raises(ValueError):
        next_power_of_two(0)


def test_seed_order_small():
    assert seed_order(2) == [1, 2]
    assert seed_order(4) == [1, 4, 2, 3]


def test_seed_order_eight_and_sixteen():
    assert seed_order(8) == [1, 8, 4, 5, 2, 7, 3, 6]
    assert seed_order(16)[:4] == [1, 16, 8, 9]


def test_seed_order_rejects_bad_size():
    with pytest.raises(ValueError):
        seed_order(6)
    with pytest.raises(ValueError):
        seed_order(1)


def test_round_name():
    assert round_name(1) == "Final"
    assert round_name(2) == "Semifinals"
    assert round_name(4) == "Quarterfinals"
    assert round_name(8) == "Round of 16"
    assert round_name(3) == "Round of 6"
    with pytest.raises(ValueError):
        round_name(0)


def test_match_loser():
    assert Match("a", "b").loser() is None
    assert Match("a", "b", "a").loser() == "b"
    assert Match("a", "b", "b").loser() == "a"


def test_four_player_first_round():
    bracket = Bracket(["A", "B", "C", "D"])
    first = bracket.rounds[0]
    assert (first[0].home, first[0].away) == ("A", "D")
    assert (first[1].home, first[1].away) == ("B", "C")
    assert bracket.round_names() == ["Semifinals", "Final"]


def test_byes_go_to_top_seeds():
    bracket = Bracket(["A", "B", "C", "D", "E"])
    winners = [m.winner for m in bracket.rounds[0]]
    assert winners == ["A", None, "B", "C"]
    second = bracket.rounds[1]
    assert (second[0].home, second[0].away) == ("A", None)
    assert (second[1].home, second[1].away) == ("B", "C")
    assert bracket.eliminated() == []


def test_pending_matches_order():
    bracket = Bracket(["A", "B", "C", "D", "E"])
    assert bracket.pending_matches() == [(1, 2, "D", "E"), (2, 2, "B", "C")]


def test_record_result_advances_to_away_side():
    bracket = Bracket(["A", "B", "C", "D", "E"])
    bracket.record_result(1, 2, "E")
    assert bracket.rounds[1][0].away == "E"
    assert bracket.pending_matches() == [(2, 1, "A", "E"), (2, 2, "B", "C")]


def test_record_result_advances_to_home_side():
    bracket = Bracket(["A", "B", "C", "D"])
    bracket.record_result(1, 1, "D")
    assert bracket.rounds[1][0].home == "D"
    assert bracket.rounds[1][0].away is None


def test_full_tournament_champion_and_eliminated():
    bracket = Bracket(["A", "B", "C", "D"])
    assert bracket.champion() is None
    bracket.record_result(1, 2, "C")
    bracket.record_result(1, 1, "A")
    bracket.record_result(2, 1, "C")
    assert bracket.champion() == "C"
    assert bracket.eliminated() == ["D", "B", "A"]
    assert bracket.pending_matches() == []


def test_record_result_errors():
    bracket = Bracket(["A", "B", "C", "D"])
    with pytest.raises(IndexError):
        bracket.record_result(3, 1, "A")
    with pytest.raises(IndexError):
        bracket.record_result(0, 1, "A")
    with pytest.raises(IndexError):
        bracket.record_result(1, 3, "A")
    with pytest.raises(ValueError):
        bracket.record_result(2, 1, "A")
    with pytest.raises(ValueError):
        bracket.record_result(1, 1, "B")
    with pytest.raises(ValueError):
        bracket.record_result(1, 1, "a")


def test_record_result_twice_rejected():
    bracket = Bracket(["A", "B"])
    bracket.record_result(1, 1, "B")
    with pytest.raises(ValueError):
        bracket.record_result(1, 1, "A")
    assert bracket.champion() == "B"


def test_last_match_index_is_valid():
    bracket = Bracket(["A", "B", "C", "D"])
    bracket.record_result(1, 2, "B")
    assert bracket.rounds[1][0].away == "B"


def test_two_player_bracket():
    bracket = Bracket(["A", "B"])
    assert bracket.round_names() == ["Final"]
    assert bracket.pending_matches() == [(1, 1, "A", "B")]


def test_constructor_errors():
    with pytest.raises(ValueError):
        Bracket(["solo"])
    with pytest.raises(ValueError):
        Bracket(["Ann", "Bob", " ann "])


def test_eight_player_round_names():
    bracket = Bracket([str(n) for n in range(1, 9)])
    assert bracket.round_names() == ["Quarterfinals", "Semifinals", "Final"]
    assert len(bracket.pending_matches()) == 4


def test_brackets_do_not_share_state():
    first = Bracket(["A", "B"])
    second = Bracket(["A", "B"])
    first.record_result(1, 1, "A")
    assert second.champion() is None
