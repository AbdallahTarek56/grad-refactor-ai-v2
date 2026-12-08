import pytest

from subject import Question, QuizSession, leaderboard, normalize_answer, streak_bonus


def quiz(count=4, points=100):
    return [Question(f"q{n}", f"ans{n}", points) for n in range(count)]


def test_normalize_answer():
    assert normalize_answer("  The  Beatles! ") == "beatles"
    assert normalize_answer("An Apple") == "apple"
    assert normalize_answer("a  tale") == "tale"
    assert normalize_answer("R2-D2") == "r2d2"


def test_normalize_keeps_words_starting_like_articles():
    assert normalize_answer("Theory") == "theory"
    assert normalize_answer("Anthem") == "anthem"
    assert normalize_answer("The The") == "the"


def test_normalize_empty():
    assert normalize_answer("") == ""
    assert normalize_answer(" ?! ") == ""


def test_streak_bonus():
    assert streak_bonus(0) == 0
    assert streak_bonus(1) == 0
    assert streak_bonus(2) == 10
    assert streak_bonus(5) == 40
    assert streak_bonus(6) == 50
    assert streak_bonus(9) == 50


def test_question_accepts():
    question = Question("Band?", "The Beatles", alternatives=("Fab Four",))
    assert question.accepts("beatles")
    assert question.accepts("the fab four!")
    assert not question.accepts("stones")
    assert not question.accepts("")


def test_first_correct_answer():
    session = QuizSession("ann", quiz())
    assert session.submit("ANS0", 10) == 100
    assert session.score == 100
    assert session.streak == 1
    assert session.current().prompt == "q1"


def test_streak_and_fast_bonus():
    session = QuizSession("ann", quiz())
    session.submit("ans0", 10)
    assert session.submit("ans1", 3) == 115
    assert session.submit("ans2", 6) == 120
    assert session.score == 335
    assert session.best_streak == 3


def test_fast_bonus_boundary():
    session = QuizSession("ann", quiz())
    assert session.submit("ans0", 5) == 105
    other = QuizSession("bob", quiz())
    assert other.submit("ans0", 5.01) == 100


def test_time_limit_boundary():
    session = QuizSession("ann", quiz())
    assert session.submit("ans0", 30) == 100
    assert session.submit("ans1", 30.5) == 0
    assert session.streak == 0
    assert session.correct == 1


def test_wrong_answer_resets_streak():
    session = QuizSession("ann", quiz())
    session.submit("ans0", 10)
    session.submit("ans1", 10)
    assert session.submit("nope", 10) == 0
    assert session.streak == 0
    assert session.best_streak == 2
    assert session.submit("ans3", 10) == 100


def test_skip():
    session = QuizSession("ann", quiz())
    session.submit("ans0", 10)
    session.skip()
    assert session.streak == 0
    assert session.answered == 1
    assert session.current().prompt == "q2"
    assert session.accuracy() == 100.0


def test_accuracy():
    session = QuizSession("ann", quiz())
    assert session.accuracy() == 0.0
    session.submit("ans0", 1)
    session.submit("x", 1)
    session.submit("ans2", 1)
    assert session.accuracy() == 66.7


def test_end_of_quiz():
    session = QuizSession("ann", quiz(1))
    session.submit("ans0", 1)
    assert session.current() is None
    with pytest.raises(ValueError):
        session.submit("ans0", 1)
    with pytest.raises(ValueError):
        session.skip()


def test_negative_seconds_does_not_advance():
    session = QuizSession("ann", quiz())
    with pytest.raises(ValueError):
        session.submit("ans0", -1)
    assert session.answered == 0
    assert session.current().prompt == "q0"


def test_points_by_category():
    questions = [
        Question("a", "x", 100, category="sport"),
        Question("b", "y", 200, category="art"),
        Question("c", "z", 100, category="sport"),
    ]
    session = QuizSession("ann", questions)
    session.submit("x", 10)
    session.submit("y", 10)
    session.submit("z", 10)
    assert session.points_by_category == {"sport": 100 + 120, "art": 210}


def test_streak_bonus_caps_in_session():
    session = QuizSession("ann", quiz(8, points=0))
    awarded = [session.submit(f"ans{n}", 10) for n in range(8)]
    assert awarded == [0, 10, 20, 30, 40, 50, 50, 50]


def test_leaderboard_order():
    a = QuizSession("bea", quiz())
    a.submit("ans0", 10)
    b = QuizSession("Al", quiz())
    b.submit("ans0", 10)
    c = QuizSession("cy", quiz())
    c.submit("ans0", 10)
    c.submit("ans1", 10)
    assert leaderboard([a, b, c]) == [("cy", 210), ("Al", 100), ("bea", 100)]


def test_leaderboard_streak_tiebreak():
    steady = QuizSession("zed", quiz(4, points=50))
    steady.submit("ans0", 10)
    steady.submit("ans1", 10)
    burst = QuizSession("amy", quiz(4, points=55))
    burst.submit("ans0", 10)
    burst.submit("x", 10)
    burst.submit("ans2", 10)
    assert (steady.score, steady.best_streak) == (110, 2)
    assert (burst.score, burst.best_streak) == (110, 1)
    assert leaderboard([burst, steady]) == [("zed", 110), ("amy", 110)]


def test_leaderboard_empty():
    assert leaderboard([]) == []


def test_sessions_do_not_share_state():
    questions = quiz()
    first = QuizSession("a", questions)
    second = QuizSession("b", questions)
    first.submit("ans0", 1)
    assert second.score == 0
    assert second.points_by_category == {}
