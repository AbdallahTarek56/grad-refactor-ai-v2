import pytest

from subject import DOWN, IDLE, UP, Elevator, parse_panel, travel_time


def test_parse_panel_labels_and_duplicates():
    assert parse_panel("3, g, B1, 3, b2") == [3, 0, -1, -2]


def test_parse_panel_empty_items():
    assert parse_panel("") == []
    assert parse_panel(" , 4,") == [4]


def test_parse_panel_errors():
    with pytest.raises(ValueError):
        parse_panel("B0")
    with pytest.raises(ValueError):
        parse_panel("roof")


def test_travel_time_basic():
    assert travel_time(0, [3, 1]) == 20.0


def test_travel_time_argument_roles():
    assert travel_time(0, [3], 3.0, 1.0) == 10.0
    assert travel_time(0, [3], 1.0, 3.0) == 6.0


def test_travel_time_empty_and_same_floor():
    assert travel_time(5, []) == 0.0
    assert travel_time(2, [2]) == 5.0


def test_travel_time_rejects_negative():
    with pytest.raises(ValueError):
        travel_time(0, [1], -1.0)
    with pytest.raises(ValueError):
        travel_time(0, [1], 1.0, -0.5)


def test_constructor_validation():
    with pytest.raises(ValueError):
        Elevator(5, 5)
    with pytest.raises(ValueError):
        Elevator(0, 10, floor=11)
    with pytest.raises(ValueError):
        Elevator(0, 10, floor=-1)
    assert Elevator(0, 10, floor=10).floor == 10


def test_request_bounds_inclusive():
    car = Elevator(-2, 10)
    assert car.request(10) is True
    assert car.request(-2) is True
    with pytest.raises(ValueError):
        car.request(11)
    with pytest.raises(ValueError):
        car.request(-3)


def test_request_duplicate_and_current_floor():
    car = Elevator(0, 10, floor=4)
    assert car.request(4) is False
    assert car.request(6) is True
    assert car.request(6) is False
    assert car.requests == {6}


def test_next_stop_idle_prefers_nearest_then_lower():
    car = Elevator(0, 10, floor=5)
    assert car.next_stop() is None
    car.request(3)
    car.request(7)
    assert car.next_stop() == 3
    other = Elevator(0, 10, floor=5)
    other.request(8)
    other.request(4)
    assert other.next_stop() == 4


def test_next_stop_respects_direction():
    car = Elevator(0, 10, floor=5, direction=UP)
    car.request(3)
    car.request(8)
    car.request(9)
    assert car.next_stop() == 8
    car.direction = DOWN
    assert car.next_stop() == 3


def test_next_stop_turns_around():
    car = Elevator(0, 10, floor=5, direction=UP)
    car.request(3)
    car.request(1)
    assert car.next_stop() == 3
    car = Elevator(0, 10, floor=5, direction=DOWN)
    car.request(7)
    car.request(9)
    assert car.next_stop() == 7


def test_step_without_requests():
    car = Elevator(0, 10, floor=3, direction=UP)
    assert car.step() == 3
    assert car.direction == IDLE
    assert car.moves == 0


def test_step_moves_and_serves():
    car = Elevator(0, 10, floor=0)
    car.request(2)
    assert car.step() == 1
    assert car.direction == UP
    assert car.served == []
    assert car.step() == 2
    assert car.served == [2]
    assert car.direction == IDLE
    assert car.moves == 2


def test_run_until_idle_order():
    car = Elevator(0, 10, floor=0)
    for floor in (5, 2, 8):
        car.request(floor)
    assert car.run_until_idle() == [2, 5, 8]
    assert car.moves == 8
    assert car.floor == 8


def test_look_keeps_direction_before_turning():
    car = Elevator(0, 10, floor=5)
    car.request(8)
    assert car.step() == 6
    car.request(3)
    assert car.run_until_idle() == [8, 3]
    assert car.moves == 8


def test_run_until_idle_step_limit():
    car = Elevator(0, 10)
    car.request(10)
    with pytest.raises(RuntimeError):
        car.run_until_idle(max_steps=9)
    car2 = Elevator(0, 10)
    car2.request(10)
    assert car2.run_until_idle(max_steps=10) == [10]


def test_run_returns_only_this_run():
    car = Elevator(0, 10)
    car.request(1)
    car.run_until_idle()
    car.request(0)
    assert car.run_until_idle() == [0]
    assert car.served == [1, 0]


def test_cars_do_not_share_requests():
    first = Elevator(0, 10)
    second = Elevator(0, 10)
    first.request(3)
    assert second.requests == set()
    assert second.served == []
