import pytest

from subject import LOST, PLAYING, WON, Minefield, count_grid, neighbours, parse_layout

LAYOUT = ["*....", ".....", "..*..", ".....", "....*"]


def field(lines=None):
    return Minefield(*parse_layout(lines or LAYOUT))


def corner():
    return field(["*..", "...", "..."])


def test_parse_layout():
    assert parse_layout(["*.", ".*", ".."]) == (3, 2, {(0, 0), (1, 1)})


def test_parse_layout_errors():
    for lines in ([], [""], ["..", "."], [".x"]):
        with pytest.raises(ValueError):
            parse_layout(lines)


def test_neighbours_corners_and_centre():
    assert neighbours((0, 0), 3, 3) == [(0, 1), (1, 0), (1, 1)]
    assert neighbours((2, 2), 3, 3) == [(1, 1), (1, 2), (2, 1)]
    assert len(neighbours((1, 1), 3, 3)) == 8
    assert neighbours((0, 1), 1, 3) == [(0, 0), (0, 2)]


def test_count_grid():
    rows, cols, mines = parse_layout(LAYOUT)
    assert count_grid(rows, cols, mines) == [
        [-1, 1, 0, 0, 0],
        [1, 2, 1, 1, 0],
        [0, 1, -1, 1, 0],
        [0, 1, 1, 2, 1],
        [0, 0, 0, 1, -1],
    ]


def test_constructor_errors():
    with pytest.raises(ValueError):
        Minefield(3, 3, {(3, 0)})
    with pytest.raises(ValueError):
        Minefield(1, 2, {(0, 0), (0, 1)})
    with pytest.raises(ValueError):
        Minefield(0, 3, set())
    assert Minefield(1, 2, {(0, 0)}).state == PLAYING


def test_reveal_number_cell_only():
    f = field()
    assert f.reveal((1, 1)) == 1
    assert f.revealed == {(1, 1)}


def test_flood_fill_stops_at_numbers():
    f = field()
    assert f.reveal((0, 4)) == 12
    assert f.render() == ["#1...", "#211.", "###1.", "###21", "#####"]
    assert f.state == PLAYING


def test_win_after_last_safe_cell():
    f = field()
    f.reveal((0, 4))
    assert f.reveal((4, 0)) == 10
    assert f.state == WON
    with pytest.raises(ValueError):
        f.reveal((0, 0))


def test_reveal_repeat_returns_zero():
    f = field()
    f.reveal((1, 1))
    assert f.reveal((1, 1)) == 0


def test_reveal_mine_loses():
    f = field()
    assert f.reveal((2, 2)) == 0
    assert f.state == LOST
    assert (2, 2) in f.revealed
    with pytest.raises(ValueError):
        f.reveal((0, 4))


def test_reveal_off_board():
    with pytest.raises(IndexError):
        field().reveal((5, 0))
    with pytest.raises(IndexError):
        field().reveal((0, -1))


def test_flags_block_reveal_and_flood():
    f = field()
    assert f.toggle_flag((0, 3)) is True
    assert f.reveal((0, 3)) == 0
    assert f.reveal((0, 4)) == 7
    assert (0, 2) not in f.revealed


def test_toggle_flag_and_mines_left():
    f = field()
    assert f.mines_left() == 3
    f.toggle_flag((0, 0))
    f.toggle_flag((1, 0))
    f.toggle_flag((1, 1))
    f.toggle_flag((1, 2))
    assert f.mines_left() == -1
    assert f.toggle_flag((1, 2)) is False
    assert f.mines_left() == 0


def test_cannot_flag_revealed():
    f = field()
    f.reveal((1, 1))
    with pytest.raises(ValueError):
        f.toggle_flag((1, 1))


def test_chord_reveals_rest():
    f = corner()
    f.reveal((1, 1))
    f.toggle_flag((0, 0))
    assert f.chord((1, 1)) == 7
    assert f.state == WON


def test_chord_needs_matching_flags():
    f = corner()
    f.reveal((1, 1))
    assert f.chord((1, 1)) == 0
    assert f.chord((2, 2)) == 0
    f.toggle_flag((0, 0))
    f.toggle_flag((0, 1))
    assert f.chord((1, 1)) == 0
    assert f.revealed == {(1, 1)}


def test_chord_with_wrong_flag_loses():
    f = corner()
    f.reveal((1, 1))
    f.toggle_flag((0, 1))
    assert f.chord((1, 1)) == 0
    assert f.state == LOST


def test_chord_on_zero_cell_does_nothing():
    f = field()
    f.reveal((0, 4))
    assert f.chord((0, 4)) == 0
    assert len(f.revealed) == 12


def test_chord_after_game_over_raises():
    f = corner()
    f.reveal((2, 2))
    assert f.state == WON
    with pytest.raises(ValueError):
        f.chord((1, 1))


def test_render_flags_and_mines():
    f = corner()
    f.toggle_flag((0, 0))
    f.toggle_flag((2, 2))
    assert f.render() == ["F##", "###", "##F"]
    assert f.render(show_mines=True) == ["*##", "###", "##F"]


def test_fields_do_not_share_state():
    mines = {(0, 0)}
    first = Minefield(3, 3, mines)
    second = Minefield(3, 3, mines)
    first.toggle_flag((1, 1))
    first.reveal((2, 2))
    assert second.flags == set()
    assert second.revealed == set()
