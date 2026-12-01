import pytest

from subject import (
    Referee,
    immediate_wins,
    is_valid_state,
    legal_moves,
    parse_board,
    winner,
    winning_line,
)


def b(text):
    return parse_board(text)


def test_parse_board():
    assert parse_board("XO.|.X.|..O") == ["X", "O", ".", ".", "X", ".", ".", ".", "O"]
    assert parse_board("x o -\n...\n..O") == ["X", "O", ".", ".", ".", ".", ".", ".", "O"]


def test_parse_board_errors():
    for text in ("XO.", "XO..X..O..", "XO?......", ""):
        with pytest.raises(ValueError):
            parse_board(text)


def test_winning_line_each_kind():
    assert winning_line(b("XXX......")) == (0, 1, 2)
    assert winning_line(b("......OOO")) == (6, 7, 8)
    assert winning_line(b("O..O..O..")) == (0, 3, 6)
    assert winning_line(b("X...X...X")) == (0, 4, 8)
    assert winning_line(b("..X.X.X..")) == (2, 4, 6)
    assert winning_line(b("XO.......")) is None


def test_winning_line_first_in_order():
    assert winning_line(b("XXXX..X..")) == (0, 1, 2)


def test_winner():
    assert winner(b("XXXOO....")) == "X"
    assert winner(b("XX.OOO...")) == "O"
    assert winner(b(".........")) is None
    with pytest.raises(ValueError):
        winner(b("XXXOOO..."))


def test_is_valid_state_counts():
    assert is_valid_state(b(".........")) is True
    assert is_valid_state(b("X........")) is True
    assert is_valid_state(b("XO.......")) is True
    assert is_valid_state(b("O........")) is False
    assert is_valid_state(b("XX.......")) is False


def test_is_valid_state_winners():
    assert is_valid_state(b("XXXOO....")) is True
    assert is_valid_state(b("XXX.OO.O.")) is False
    assert is_valid_state(b("OOOXX.X..")) is True
    assert is_valid_state(b("OOOXXX...")) is False
    assert is_valid_state(b("OOOXX.XX.")) is False


def test_legal_moves():
    assert legal_moves(b(".........")) == list(range(1, 10))
    assert legal_moves(b("XO.XO....")) == [3, 6, 7, 8, 9]
    assert legal_moves(b("XXXOO....")) == []


def test_immediate_wins():
    board = b("XX.OO....")
    assert immediate_wins(board, "X") == [3]
    assert immediate_wins(board, "O") == [6]
    assert immediate_wins(b("X.X.X...."), "X") == [2, 7, 9]
    assert immediate_wins(b("........."), "X") == []


def test_immediate_wins_errors_and_finished():
    with pytest.raises(ValueError):
        immediate_wins(b("........."), "x")
    assert immediate_wins(b("XXXOO...."), "O") == []


def test_referee_x_wins():
    ref = Referee()
    for position in (1, 4, 2, 5):
        assert ref.play(position) == "in progress"
    assert ref.play(3) == "X wins"
    assert ref.render() == "XXX\nOO.\n..."


def test_referee_o_wins():
    ref = Referee()
    for position in (1, 4, 2, 5, 9):
        ref.play(position)
    assert ref.play(6) == "O wins"


def test_referee_draw():
    ref = Referee()
    results = [ref.play(p) for p in (1, 2, 3, 5, 4, 6, 8, 7, 9)]
    assert results[-1] == "draw"
    assert results[:-1] == ["in progress"] * 8
    assert ref.render() == "XOX\nXOO\nOXX"


def test_win_on_last_cell_is_not_draw():
    ref = Referee()
    for position in (1, 2, 3, 4, 8, 6, 5, 7):
        assert ref.play(position) == "in progress"
    assert ref.play(9) == "X wins"


def test_turns_alternate():
    ref = Referee()
    assert ref.to_move == "X"
    ref.play(5)
    assert ref.to_move == "O"
    assert ref.board[4] == "X"


def test_play_errors_leave_board():
    ref = Referee()
    ref.play(5)
    for position in (5, 0, 10):
        with pytest.raises(ValueError):
            ref.play(position)
    assert ref.history == [5]
    assert ref.to_move == "O"
    assert ref.play(9) == "in progress"
    assert ref.board[8] == "O"


def test_play_after_game_over():
    ref = Referee()
    for position in (1, 4, 2, 5, 3):
        ref.play(position)
    with pytest.raises(ValueError):
        ref.play(9)


def test_undo():
    ref = Referee()
    assert ref.undo() is None
    ref.play(1)
    ref.play(2)
    assert ref.undo() == 2
    assert ref.board[1] == "."
    assert ref.to_move == "O"


def test_referees_do_not_share_board():
    first = Referee()
    second = Referee()
    first.play(1)
    assert second.board == ["."] * 9
    assert second.history == []
