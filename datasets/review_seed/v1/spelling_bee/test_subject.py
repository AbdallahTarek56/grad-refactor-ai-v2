import pytest

from subject import BeeGame, Puzzle, Rejected, hint_grid, max_score, rank_for

WORDS = {"tackled", "tack", "lack", "deal", "decal", "talked", "deck", "ate", "stacked", "cake"}


def puzzle():
    return Puzzle("a", "tckled")


def test_puzzle_normalizes():
    p = Puzzle(" A ", "TCKLED")
    assert p.centre == "a"
    assert p.letters == set("atckled")


def test_puzzle_validation():
    for centre, outer in (("ab", "tckled"), ("a", "tckle"), ("a", "tckla"), ("1", "tckled"),
                          ("a", "tckle1"), ("a", "tcklee")):
        with pytest.raises(ValueError):
            Puzzle(centre, outer)


def test_problem_rules():
    p = puzzle()
    assert p.problem("ate") == "too_short"
    assert p.problem("deck") == "missing_centre"
    assert p.problem("stacked") == "bad_letter"
    assert p.problem("TACK") is None


def test_problem_order_and_length_boundary():
    p = puzzle()
    assert p.problem("sat") == "too_short"
    assert p.problem("dec") == "too_short"
    assert p.problem("lead") is None


def test_is_pangram():
    p = puzzle()
    assert p.is_pangram("tackled") is True
    assert p.is_pangram("TACKLED") is True
    assert p.is_pangram("talked") is False


def test_word_score():
    p = puzzle()
    assert p.word_score("tack") == 1
    assert p.word_score("decal") == 5
    assert p.word_score("talked") == 6
    assert p.word_score("tackled") == 14


def test_max_score():
    assert max_score(puzzle(), WORDS) == 29
    assert max_score(puzzle(), {"deck", "ate"}) == 0
    assert max_score(puzzle(), set()) == 0


def test_rank_for_thresholds():
    expected = {0: "Beginner", 1: "Good Start", 2: "Moving Up", 3: "Good", 4: "Good",
                5: "Solid", 7: "Solid", 8: "Nice", 12: "Great", 14: "Great",
                15: "Amazing", 20: "Amazing", 21: "Genius", 29: "Genius"}
    for score, name in expected.items():
        assert rank_for(score, 29) == name, score


def test_rank_for_exact_percentages():
    assert rank_for(70, 100) == "Genius"
    assert rank_for(69, 100) == "Amazing"
    assert rank_for(2, 100) == "Good Start"
    assert rank_for(1, 100) == "Beginner"


def test_rank_for_bad_maximum():
    with pytest.raises(ValueError):
        rank_for(0, 0)


def test_hint_grid():
    assert hint_grid(["tack", "Tackled", "deal", "a"]) == {"de": 1, "ta": 2}
    assert list(hint_grid(["zz", "ab", "mm"])) == ["ab", "mm", "zz"]
    assert hint_grid([]) == {}


def test_game_answers_and_maximum():
    game = BeeGame(puzzle(), WORDS)
    assert game.answers == {"tackled", "tack", "lack", "deal", "decal", "talked", "cake"}
    assert game.maximum == 29


def test_game_guess_scores():
    game = BeeGame(puzzle(), WORDS)
    assert game.guess(" Tackled ") == 14
    assert game.guess("deal") == 1
    assert game.score == 15
    assert game.found == ["tackled", "deal"]
    assert game.rank() == "Amazing"


def test_game_rejections():
    game = BeeGame(puzzle(), WORDS)
    cases = {"ate": "too_short", "deck": "missing_centre", "stacked": "bad_letter",
             "lead": "not_in_list"}
    for word, reason in cases.items():
        with pytest.raises(Rejected) as info:
            game.guess(word)
        assert info.value.reason == reason
    assert game.score == 0
    assert game.found == []


def test_game_already_found():
    game = BeeGame(puzzle(), WORDS)
    game.guess("cake")
    with pytest.raises(Rejected) as info:
        game.guess("CAKE")
    assert info.value.reason == "already_found"
    assert game.score == 1


def test_rejected_is_value_error():
    game = BeeGame(puzzle(), WORDS)
    with pytest.raises(ValueError):
        game.guess("zzzz")


def test_game_rank_progress():
    game = BeeGame(puzzle(), WORDS)
    assert game.rank() == "Beginner"
    game.guess("talked")
    assert game.rank() == "Solid"
    game.guess("decal")
    assert game.rank() == "Nice"


def test_remaining_hints():
    game = BeeGame(puzzle(), WORDS)
    assert game.remaining_hints() == {"ca": 1, "de": 2, "la": 1, "ta": 3}
    game.guess("tack")
    game.guess("deal")
    assert game.remaining_hints() == {"ca": 1, "de": 1, "la": 1, "ta": 2}


def test_games_do_not_share_found():
    first = BeeGame(puzzle(), WORDS)
    second = BeeGame(puzzle(), WORDS)
    first.guess("tack")
    assert second.found == []
    assert second.score == 0
