import pytest

from subject import (
    ACROSS,
    DOWN,
    Crossword,
    Entry,
    entries,
    is_symmetric,
    is_white,
    numbering,
    parse_grid,
    short_entries,
)

FIVE = ["..#..", ".....", "#...#", ".....", "..#.."]
RING = ["...", ".#.", "..."]


def test_parse_grid_uppercases():
    assert parse_grid(["a.#", "..b"]) == [["A", ".", "#"], [".", ".", "B"]]


def test_parse_grid_errors():
    for rows in ([], ["..", "."], ["", ""], ["a1"], [". "]):
        with pytest.raises(ValueError):
            parse_grid(rows)


def test_is_white_bounds():
    grid = parse_grid(RING)
    assert is_white(grid, 0, 0) is True
    assert is_white(grid, 1, 1) is False
    assert is_white(grid, 2, 2) is True
    assert is_white(grid, -1, 0) is False
    assert is_white(grid, 0, 3) is False
    assert is_white(grid, 3, 0) is False


def test_ring_entries_skip_single_cells():
    assert entries(parse_grid(RING)) == [
        Entry(1, ACROSS, 0, 0, 3),
        Entry(1, DOWN, 0, 0, 3),
        Entry(2, DOWN, 0, 2, 3),
        Entry(3, ACROSS, 2, 0, 3),
    ]


def test_numbering_five_by_five():
    assert numbering(parse_grid(FIVE)) == {
        (0, 0): 1, (0, 1): 2, (0, 3): 3, (0, 4): 4, (1, 0): 5, (1, 2): 6,
        (2, 1): 7, (3, 0): 8, (3, 4): 9, (4, 0): 10, (4, 3): 11,
    }


def test_entries_lengths_and_order():
    found = entries(parse_grid(FIVE))
    assert len(found) == 14
    assert found[1] == Entry(1, DOWN, 0, 0, 2)
    assert found[2] == Entry(2, DOWN, 0, 1, 5)
    assert Entry(6, DOWN, 1, 2, 3) in found
    assert Entry(7, ACROSS, 2, 1, 3) in found
    assert found[-1] == Entry(11, ACROSS, 4, 3, 2)


def test_short_entries():
    short = short_entries(parse_grid(FIVE))
    assert [(e.number, e.direction) for e in short] == [
        (1, ACROSS), (1, DOWN), (3, ACROSS), (4, DOWN),
        (8, DOWN), (9, DOWN), (10, ACROSS), (11, ACROSS),
    ]


def test_short_entries_threshold_is_strict():
    grid = parse_grid(FIVE)
    assert short_entries(grid, 2) == []
    assert len(short_entries(grid, 4)) == 10
    assert short_entries(parse_grid(RING), 3) == []


def test_symmetry():
    assert is_symmetric(parse_grid(FIVE)) is True
    assert is_symmetric(parse_grid(RING)) is True
    assert is_symmetric(parse_grid(["#..", "...", "..."])) is False
    assert is_symmetric(parse_grid(["#..", "...", "..#"])) is True


def test_symmetry_ignores_letters():
    assert is_symmetric(parse_grid(["A..", ".#.", "..z"])) is True


def test_fill_counts_new_cells():
    puzzle = Crossword(RING)
    assert puzzle.fill(1, "across", "cat") == 3
    assert puzzle.fill(1, "DOWN", " cow ") == 2
    assert puzzle.word_at(1, "down") == "COW"
    assert puzzle.fill(2, "down", "tea") == 2
    assert puzzle.word_at(3, "Across") == "W.A"


def test_fill_same_word_again():
    puzzle = Crossword(RING)
    puzzle.fill(1, "across", "cat")
    assert puzzle.fill(1, "across", "CAT") == 0


def test_fill_clash_leaves_grid():
    puzzle = Crossword(RING)
    puzzle.fill(1, "across", "cat")
    with pytest.raises(ValueError):
        puzzle.fill(1, "down", "dog")
    assert puzzle.word_at(1, "down") == "C.."


def test_fill_bad_words():
    puzzle = Crossword(RING)
    with pytest.raises(ValueError):
        puzzle.fill(1, "across", "cats")
    with pytest.raises(ValueError):
        puzzle.fill(1, "across", "ca")
    with pytest.raises(ValueError):
        puzzle.fill(1, "across", "c4t")
    assert puzzle.completion() == 0.0


def test_entry_lookup_errors():
    puzzle = Crossword(RING)
    with pytest.raises(ValueError):
        puzzle.word_at(1, "diagonal")
    with pytest.raises(KeyError):
        puzzle.word_at(2, "across")


def test_completion():
    puzzle = Crossword(RING)
    puzzle.fill(1, "across", "cat")
    puzzle.fill(1, "down", "cow")
    puzzle.fill(2, "down", "tea")
    assert puzzle.completion() == 87.5
    puzzle.fill(3, "across", "wha")
    assert puzzle.completion() == 100.0


def test_completion_counts_given_letters():
    puzzle = Crossword(["ab#", "..."])
    assert puzzle.completion() == 40.0


def test_crosswords_do_not_share_grid():
    first = Crossword(RING)
    second = Crossword(RING)
    first.fill(1, "across", "cat")
    assert second.word_at(1, "across") == "..."
