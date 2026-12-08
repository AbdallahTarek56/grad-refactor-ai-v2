import pytest

from subject import (
    LadderGame,
    check_ladder,
    hamming,
    is_step,
    neighbours,
    normalize,
    shortest_ladder,
)

WORDS = {"cold", "cord", "card", "ward", "warm", "word", "worm", "corm", "wore", "core", "wold"}


def test_normalize():
    assert normalize("  Cold ") == "cold"
    for bad in ("", "   ", "co1d", "co ld"):
        with pytest.raises(ValueError):
            normalize(bad)


def test_hamming():
    assert hamming("cold", "cord") == 1
    assert hamming("COLD", "cold") == 0
    assert hamming("cold", "warm") == 4
    with pytest.raises(ValueError):
        hamming("cold", "colds")


def test_is_step():
    assert is_step("cold", "CORD") is True
    assert is_step("cold", "cold") is False
    assert is_step("cold", "card") is False
    assert is_step("cold", "colds") is False


def test_neighbours_sorted():
    assert neighbours("cord", WORDS) == ["card", "cold", "core", "corm", "word"]
    assert neighbours("CORD", WORDS) == ["card", "cold", "core", "corm", "word"]
    assert neighbours("zzzz", WORDS) == []


def test_check_ladder_valid():
    assert check_ladder(["cold", "cord", "card", "ward", "warm"], WORDS) == []
    assert check_ladder([" COLD", "Cord"], WORDS) == []


def test_check_ladder_problems_in_order():
    steps = ["cold", "cord", "cold", "xxxx", "warm"]
    assert check_ladder(steps, WORDS) == [
        (2, "repeat"),
        (3, "unknown"),
        (3, "not_one_letter"),
        (4, "not_one_letter"),
    ]


def test_check_ladder_first_word_unknown():
    assert check_ladder(["bold", "cold"], WORDS) == [(0, "unknown")]


def test_check_ladder_too_short():
    with pytest.raises(ValueError):
        check_ladder(["cold"], WORDS)


def test_shortest_ladder():
    assert shortest_ladder("cold", "warm", WORDS) == ["cold", "cord", "card", "ward", "warm"]
    assert shortest_ladder("cold", "core", WORDS) == ["cold", "cord", "core"]


def test_shortest_ladder_alphabetical_tiebreak():
    assert shortest_ladder("COLD", "word", WORDS) == ["cold", "cord", "word"]


def test_shortest_ladder_start_outside_dictionary():
    assert shortest_ladder("bold", "cord", WORDS) == ["bold", "cold", "cord"]


def test_shortest_ladder_trivial_and_impossible():
    assert shortest_ladder("Cold", "cold", WORDS) == ["cold"]
    assert shortest_ladder("cold", "colds", WORDS) is None
    assert shortest_ladder("cold", "bold", WORDS) is None
    assert shortest_ladder("cold", "warm", {"warm"}) is None


def test_game_optimal_play():
    game = LadderGame("cold", "warm", WORDS)
    assert game.optimal == 4
    for word in ("cord", "card", "ward"):
        assert game.play(word) is False
    assert game.score() is None
    assert game.play("WARM") is True
    assert game.moves == 4
    assert game.score() == 100


def test_game_longer_path_score():
    game = LadderGame("cold", "core", WORDS)
    for word in ("wold", "word", "wore"):
        game.play(word)
    assert game.play("core") is True
    assert game.moves == 4
    assert game.score() == 80


def test_game_score_never_negative():
    game = LadderGame("cold", "cord", WORDS)
    game.optimal = -20
    game.play("cord")
    assert game.score() == 0


def test_game_rejects_bad_moves():
    game = LadderGame("cold", "warm", WORDS)
    with pytest.raises(ValueError):
        game.play("bold")
    with pytest.raises(ValueError):
        game.play("card")
    with pytest.raises(ValueError):
        game.play("cold")
    assert game.path == ["cold"]


def test_game_rejects_play_after_solved():
    game = LadderGame("cold", "cord", WORDS)
    game.play("cord")
    with pytest.raises(ValueError):
        game.play("card")


def test_game_undo():
    game = LadderGame("cold", "warm", WORDS)
    assert game.undo() is None
    game.play("cord")
    assert game.undo() == "cord"
    assert game.path == ["cold"]
    assert game.moves == 0


def test_game_unsolvable():
    with pytest.raises(ValueError):
        LadderGame("cold", "bold", WORDS)


def test_games_do_not_share_paths():
    first = LadderGame("cold", "warm", WORDS)
    second = LadderGame("cold", "warm", WORDS)
    first.play("cord")
    assert second.path == ["cold"]
