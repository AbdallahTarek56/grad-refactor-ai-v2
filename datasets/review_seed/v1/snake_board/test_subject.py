import pytest

from subject import SnakeGame, parse_direction, run_moves


def game(body=None, direction="R", size=5):
    return SnakeGame(size, size, body or [(2, 2), (2, 1), (2, 0)], direction)


def test_parse_direction():
    assert parse_direction("u") == "U"
    assert parse_direction(" left ") == "L"
    assert parse_direction("Right") == "R"
    assert parse_direction("DOWN") == "D"
    for bad in ("x", "", "upward"):
        with pytest.raises(ValueError):
            parse_direction(bad)


def test_constructor_validation():
    with pytest.raises(ValueError):
        SnakeGame(2, 5, [(0, 0)])
    with pytest.raises(ValueError):
        SnakeGame(5, 2, [(0, 0)])
    with pytest.raises(ValueError):
        SnakeGame(5, 5, [])
    with pytest.raises(ValueError):
        SnakeGame(5, 5, [(0, 0), (0, 1), (0, 0)])
    with pytest.raises(ValueError):
        SnakeGame(5, 5, [(0, 5)])
    with pytest.raises(ValueError):
        SnakeGame(5, 5, [(0, 0), (0, 2)])


def test_minimum_board():
    assert SnakeGame(3, 3, [(0, 0)]).width == 3


def test_in_bounds_edges():
    g = SnakeGame(4, 3, [(0, 0)])
    assert g.in_bounds((2, 3)) is True
    assert g.in_bounds((3, 0)) is False
    assert g.in_bounds((0, 4)) is False
    assert g.in_bounds((-1, 0)) is False


def test_step_moves_body():
    g = game()
    assert g.step() == "moved"
    assert g.body == [(2, 3), (2, 2), (2, 1)]
    assert g.steps == 1
    assert g.score == 0


def test_wall_collision_keeps_body():
    g = game()
    g.step()
    g.step()
    assert g.step() == "wall"
    assert g.alive is False
    assert g.body == [(2, 4), (2, 3), (2, 2)]
    assert g.steps == 2
    with pytest.raises(RuntimeError):
        g.step()


def test_eating_grows_and_scores():
    g = game()
    g.place_food((2, 3))
    assert g.step() == "ate"
    assert g.body == [(2, 3), (2, 2), (2, 1), (2, 0)]
    assert g.score == 10
    assert g.food is None


def test_self_collision():
    g = game(body=[(2, 1), (2, 2), (1, 2), (1, 1), (1, 0)], direction="L")
    assert g.turn("U") is True
    assert g.step() == "self"
    assert g.alive is False


def test_moving_into_tail_is_allowed():
    g = game(body=[(1, 1), (1, 2), (2, 2), (2, 1)], direction="L")
    g.turn("D")
    assert g.step() == "moved"
    assert g.body == [(2, 1), (1, 1), (1, 2), (2, 2)]


def test_reverse_turn_ignored():
    g = game()
    assert g.turn("L") is False
    assert g.direction == "R"
    assert g.turn("up") is True
    assert g.direction == "U"


def test_single_cell_can_reverse():
    g = SnakeGame(5, 5, [(2, 2)], "R")
    assert g.turn("L") is True
    assert g.step() == "moved"
    assert g.body == [(2, 1)]


def test_place_food_rules():
    g = game()
    with pytest.raises(ValueError):
        g.place_food((2, 1))
    with pytest.raises(ValueError):
        g.place_food((5, 0))
    g.place_food((0, 0))
    g.place_food((4, 4))
    assert g.food == (4, 4)


def test_free_cells():
    g = SnakeGame(3, 3, [(0, 0)])
    g.place_food((1, 1))
    assert g.free_cells() == [(0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1), (2, 2)]
    assert len(SnakeGame(3, 3, [(0, 0)]).free_cells()) == 8


def test_render():
    g = SnakeGame(3, 3, [(1, 1), (1, 0)])
    g.place_food((0, 2))
    assert g.render() == ["..*", "oH.", "..."]


def test_render_without_food_rectangular():
    g = SnakeGame(4, 3, [(0, 3), (0, 2), (1, 2)])
    assert g.render() == ["..oH", "..o.", "...."]


def test_run_moves_stops_on_death():
    g = game(body=[(2, 2), (2, 1)])
    assert run_moves(g, "RRRR") == ["moved", "moved", "wall"]
    assert g.alive is False


def test_run_moves_with_turns_and_food():
    g = game(body=[(2, 2), (2, 1)])
    g.place_food((1, 2))
    assert run_moves(g, "UL") == ["ate", "moved"]
    assert g.body == [(1, 1), (1, 2), (2, 2)]
    assert g.steps == 2


def test_run_moves_ignored_reversal_still_steps():
    g = game(body=[(2, 2), (2, 1)])
    assert run_moves(g, "L") == ["moved"]
    assert g.body[0] == (2, 3)
    assert run_moves(g, "") == []


def test_games_do_not_share_body():
    body = [(2, 2), (2, 1)]
    first = game(body=body)
    second = game(body=body)
    first.step()
    assert second.body == [(2, 2), (2, 1)]
    assert body == [(2, 2), (2, 1)]
