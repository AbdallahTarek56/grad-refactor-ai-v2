import pytest

from subject import COUNTER, TurnOrder, apply_card, seat_from_dealer, turn_summary


def test_seat_from_dealer():
    assert seat_from_dealer(["a", "b", "c"], "a") == ["b", "c", "a"]
    assert seat_from_dealer(["a", "b", "c"], "c") == ["a", "b", "c"]
    assert seat_from_dealer(["a", "b", "c"], "b") == ["c", "a", "b"]


def test_seat_from_dealer_missing():
    with pytest.raises(ValueError):
        seat_from_dealer(["a", "b"], "A")


def test_constructor_validation():
    with pytest.raises(ValueError):
        TurnOrder(["solo"])
    with pytest.raises(ValueError):
        TurnOrder(["Ann", "ann"])


def test_first_player():
    assert TurnOrder(["a", "b", "c"]).current == "a"
    assert TurnOrder(["a", "b", "c"], first="b").current == "b"


def test_advance_cycles_and_counts():
    order = TurnOrder(["a", "b", "c"])
    assert order.advance() == "b"
    assert order.advance() == "c"
    assert order.advance() == "a"
    assert order.turns == {"a": 1, "b": 1, "c": 1}
    assert order.history == ["a", "b", "c"]


def test_reverse():
    order = TurnOrder(["a", "b", "c"])
    order.reverse()
    assert order.direction == COUNTER
    assert order.advance() == "c"
    assert order.advance() == "b"
    order.reverse()
    assert order.advance() == "c"


def test_skip_once_and_reset():
    order = TurnOrder(["a", "b", "c", "d"])
    order.skip()
    assert order.peek_next() == "c"
    assert order.advance() == "c"
    assert order.pending_skips == 0
    assert order.advance() == "d"


def test_skips_accumulate():
    order = TurnOrder(["a", "b", "c", "d"])
    order.skip()
    order.skip()
    assert order.advance() == "d"
    other = TurnOrder(["a", "b", "c", "d"])
    other.skip(2)
    assert other.advance() == "d"


def test_skip_wraps_around_table():
    order = TurnOrder(["a", "b", "c"], first="c")
    order.skip(3)
    assert order.advance() == "a"


def test_skip_rejects_zero():
    with pytest.raises(ValueError):
        TurnOrder(["a", "b"]).skip(0)


def test_peek_next_does_not_move():
    order = TurnOrder(["a", "b", "c"])
    assert order.peek_next() == "b"
    assert order.current == "a"
    assert order.history == []


def test_apply_skip_and_reverse():
    order = TurnOrder(["a", "b", "c", "d"])
    assert apply_card(order, "SKIP") == (None, 0)
    assert order.current == "c"
    other = TurnOrder(["a", "b", "c", "d"])
    assert apply_card(other, " reverse ") == (None, 0)
    assert other.current == "d"


def test_apply_draw_two():
    order = TurnOrder(["a", "b", "c", "d"])
    assert apply_card(order, "draw2") == ("b", 2)
    assert order.current == "c"
    order.reverse()
    assert apply_card(order, "Draw2") == ("b", 2)
    assert order.current == "a"


def test_apply_reverse_with_two_players_is_skip():
    order = TurnOrder(["a", "b"])
    apply_card(order, "reverse")
    assert order.current == "a"
    assert order.direction == 1
    assert order.turns == {"a": 1, "b": 0}


def test_apply_number_card():
    order = TurnOrder(["a", "b", "c"])
    assert apply_card(order, "7") == (None, 0)
    assert order.current == "b"


def test_eliminate_current_clockwise():
    order = TurnOrder(["a", "b", "c", "d"], first="b")
    order.eliminate("b")
    assert order.current == "c"
    assert order.players == ["a", "c", "d"]
    order2 = TurnOrder(["a", "b", "c"], first="c")
    order2.eliminate("c")
    assert order2.current == "a"


def test_eliminate_current_counter_clockwise():
    order = TurnOrder(["a", "b", "c", "d"], first="b")
    order.reverse()
    order.eliminate("b")
    assert order.current == "a"
    order2 = TurnOrder(["a", "b", "c"])
    order2.reverse()
    order2.eliminate("a")
    assert order2.current == "c"


def test_eliminate_other_players_keeps_current():
    order = TurnOrder(["a", "b", "c", "d"], first="c")
    order.eliminate("a")
    assert order.current == "c"
    order.eliminate("d")
    assert order.current == "c"
    assert order.advance() == "b"


def test_eliminate_errors_and_winner():
    order = TurnOrder(["a", "b", "c"])
    with pytest.raises(KeyError):
        order.eliminate("z")
    assert order.winner() is None
    order.eliminate("a")
    order.eliminate("c")
    assert order.winner() == "b"
    with pytest.raises(ValueError):
        order.eliminate("b")


def test_turn_summary():
    order = TurnOrder(["a", "b", "c"])
    order.advance()
    order.advance()
    order.advance()
    order.advance()
    assert turn_summary(order) == [("a", 2), ("b", 1), ("c", 1)]
    order.eliminate("a")
    assert turn_summary(order)[0] == ("a", 2)


def test_orders_do_not_share_state():
    players = ["a", "b"]
    first = TurnOrder(players)
    second = TurnOrder(players)
    first.advance()
    first.eliminate("a")
    assert second.players == ["a", "b"]
    assert second.turns == {"a": 0, "b": 0}
