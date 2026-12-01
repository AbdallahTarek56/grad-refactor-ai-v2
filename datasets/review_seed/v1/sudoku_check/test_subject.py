import pytest

from subject import (
    Board,
    box_index,
    candidates,
    find_conflicts,
    format_grid,
    is_solved,
    parse_grid,
)

PUZZLE = """
53..7....
6..195...
.98....6.
8...6...3
4..8.3..1
7...2...6
.6....28.
...419..5
....8..79
"""

SOLUTION = """
534678912
672195348
198342567
859761423
426853791
713924856
961537284
287419635
345286179
"""


def empty():
    return [[0] * 9 for _ in range(9)]


def test_parse_grid_values():
    grid = parse_grid(PUZZLE)
    assert grid[0] == [5, 3, 0, 0, 7, 0, 0, 0, 0]
    assert grid[8][8] == 9
    assert len(grid) == 9


def test_parse_grid_zero_is_empty():
    grid = parse_grid("0" * 81)
    assert grid == empty()


def test_parse_grid_errors():
    with pytest.raises(ValueError):
        parse_grid("." * 80)
    with pytest.raises(ValueError):
        parse_grid("." * 82)
    with pytest.raises(ValueError):
        parse_grid("x" + "." * 80)


def test_format_grid_round_trip():
    text = format_grid(parse_grid(PUZZLE))
    assert text.splitlines()[0] == "53..7...."
    assert parse_grid(text) == parse_grid(PUZZLE)


def test_box_index():
    assert box_index(0, 0) == 0
    assert box_index(2, 6) == 2
    assert box_index(4, 5) == 4
    assert box_index(6, 2) == 6
    assert box_index(8, 8) == 8
    assert box_index(3, 0) == 3


def test_box_index_bounds():
    with pytest.raises(ValueError):
        box_index(9, 0)
    with pytest.raises(ValueError):
        box_index(0, -1)


def test_no_conflicts_in_puzzle_or_empty():
    assert find_conflicts(parse_grid(PUZZLE)) == []
    assert find_conflicts(empty()) == []


def test_row_conflict_reports_both_cells():
    grid = parse_grid(PUZZLE)
    grid[0][2] = 5
    assert find_conflicts(grid) == [(0, 0), (0, 2)]


def test_column_and_box_conflicts():
    grid = empty()
    grid[0][0] = 1
    grid[8][0] = 1
    assert find_conflicts(grid) == [(0, 0), (8, 0)]
    grid = empty()
    grid[0][0] = 1
    grid[1][1] = 1
    assert find_conflicts(grid) == [(0, 0), (1, 1)]


def test_same_digit_in_different_units_is_fine():
    grid = empty()
    grid[0][0] = 1
    grid[3][3] = 1
    assert find_conflicts(grid) == []


def test_is_solved():
    assert is_solved(parse_grid(SOLUTION)) is True
    assert is_solved(parse_grid(PUZZLE)) is False
    broken = parse_grid(SOLUTION)
    broken[0][0], broken[0][1] = broken[0][1], broken[0][0]
    assert is_solved(broken) is False


def test_candidates():
    grid = parse_grid(PUZZLE)
    assert candidates(grid, 0, 2) == [1, 2, 4]
    assert candidates(grid, 4, 4) == [5]
    assert candidates(grid, 0, 0) == []
    assert candidates(empty(), 8, 8) == list(range(1, 10))


def test_candidates_out_of_range():
    with pytest.raises(ValueError):
        candidates(empty(), 0, 9)


def test_board_place_and_progress():
    board = Board(parse_grid(PUZZLE))
    assert len(board.givens) == 30
    assert board.filled() == 30
    assert board.progress() == 0.0
    assert board.place(0, 2, 4) is True
    assert board.filled() == 31
    assert board.progress() == 2.0


def test_board_place_clash_is_kept():
    board = Board(parse_grid(PUZZLE))
    assert board.place(0, 2, 5) is False
    assert board.grid[0][2] == 5


def test_board_rejects_givens_and_bad_digits():
    board = Board(parse_grid(PUZZLE))
    with pytest.raises(ValueError):
        board.place(0, 0, 1)
    with pytest.raises(ValueError):
        board.place(0, 2, 10)
    with pytest.raises(ValueError):
        board.place(0, 2, -1)
    assert board.history == []


def test_board_undo():
    board = Board(parse_grid(PUZZLE))
    assert board.undo() is False
    board.place(0, 2, 4)
    board.place(0, 2, 1)
    assert board.undo() is True
    assert board.grid[0][2] == 4
    assert board.undo() is True
    assert board.grid[0][2] == 0
    assert board.history == []


def test_board_clear_with_zero():
    board = Board(parse_grid(PUZZLE))
    board.place(0, 2, 4)
    assert board.place(0, 2, 0) is True
    assert board.filled() == 30


def test_full_board_progress():
    assert Board(parse_grid(SOLUTION)).progress() == 100.0


def test_board_copies_puzzle():
    puzzle = parse_grid(PUZZLE)
    first = Board(puzzle)
    second = Board(puzzle)
    first.place(0, 2, 4)
    assert puzzle[0][2] == 0
    assert second.grid[0][2] == 0
