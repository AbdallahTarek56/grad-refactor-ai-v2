import pytest

from subject import (
    BLACK,
    WHITE,
    ChessClock,
    ClockError,
    format_clock,
    other,
    parse_time_control,
)


def test_other_colour():
    assert other(WHITE) == BLACK
    assert other(BLACK) == WHITE


def test_other_rejects_unknown_and_case():
    with pytest.raises(ValueError):
        other("White")
    with pytest.raises(ValueError):
        other("red")


def test_parse_with_increment():
    assert parse_time_control("5+3") == (300_000, 3_000)


def test_parse_without_increment_and_whitespace():
    assert parse_time_control("10") == (600_000, 0)
    assert parse_time_control(" 3 + 2 ") == (180_000, 2_000)


def test_parse_minimum_base_and_zero_increment():
    assert parse_time_control("1+0") == (60_000, 0)


def test_parse_rejects_bad_input():
    with pytest.raises(ValueError):
        parse_time_control("0+5")
    with pytest.raises(ValueError):
        parse_time_control("5+-1")
    with pytest.raises(ValueError):
        parse_time_control("five+3")


def test_format_long_form():
    assert format_clock(61_000) == "1:01"
    assert format_clock(59_999) == "0:59"
    assert format_clock(4_500_000) == "75:00"


def test_format_ten_second_boundary():
    assert format_clock(10_000) == "0:10"
    assert format_clock(9_999) == "9.9"
    assert format_clock(1_250) == "1.2"


def test_format_zero_and_negative():
    assert format_clock(0) == "0.0"
    assert format_clock(-500) == "0.0"
    assert format_clock(1) == "0.0"
    assert format_clock(100) == "0.1"


def test_constructor_validation():
    with pytest.raises(ValueError):
        ChessClock(0)
    with pytest.raises(ValueError):
        ChessClock(60_000, increment_ms=-1)
    with pytest.raises(ValueError):
        ChessClock(60_000, delay_ms=-1)
    with pytest.raises(ValueError):
        ChessClock(60_000, increment_ms=1_000, delay_ms=1_000)


def test_press_with_increment_passes_turn():
    clock = ChessClock(60_000, increment_ms=2_000)
    assert clock.press(5_000) == 57_000
    assert clock.to_move == BLACK
    assert clock.remaining == {WHITE: 57_000, BLACK: 60_000}
    assert clock.press(1_000) == 61_000
    assert clock.to_move == WHITE
    assert clock.moves == {WHITE: 1, BLACK: 1}


def test_delay_boundary():
    clock = ChessClock(60_000, delay_ms=3_000)
    assert clock.charge_for(3_000) == 0
    assert clock.charge_for(3_001) == 1
    assert clock.charge_for(2_999) == 0
    assert clock.press(3_001) == 59_999


def test_charge_without_delay_and_negative():
    clock = ChessClock(60_000)
    assert clock.charge_for(1_234) == 1_234
    with pytest.raises(ValueError):
        clock.charge_for(-1)


def test_flag_exactly_at_remaining():
    clock = ChessClock(60_000, increment_ms=5_000)
    assert clock.press(60_000) == 0
    assert clock.flagged == WHITE
    assert clock.remaining[WHITE] == 0
    assert clock.to_move == WHITE
    assert clock.moves[WHITE] == 0
    assert clock.used[WHITE] == 60_000


def test_one_ms_short_of_flag():
    clock = ChessClock(60_000, increment_ms=5_000)
    assert clock.press(59_999) == 5_001
    assert clock.flagged is None


def test_press_after_flag_raises():
    clock = ChessClock(1_000)
    clock.press(2_000)
    with pytest.raises(ClockError):
        clock.press(1)
    assert clock.used[WHITE] == 1_000


def test_add_time():
    clock = ChessClock(60_000)
    assert clock.add_time(BLACK, 120_000) == 180_000
    assert clock.remaining[WHITE] == 60_000
    with pytest.raises(ValueError):
        clock.add_time(BLACK, 0)
    with pytest.raises(ValueError):
        clock.add_time("blue", 10)


def test_add_time_after_flag():
    clock = ChessClock(1_000)
    clock.press(1_000)
    with pytest.raises(ClockError):
        clock.add_time(BLACK, 1_000)


def test_leader():
    clock = ChessClock(60_000)
    assert clock.leader() is None
    clock.press(1)
    assert clock.leader() == BLACK
    clock.press(2)
    assert clock.leader() == WHITE


def test_move_number_counts_black_moves():
    clock = ChessClock(60_000)
    assert clock.move_number() == 1
    clock.press(10)
    assert clock.move_number() == 1
    clock.press(10)
    assert clock.move_number() == 2


def test_average_move_time_floors():
    clock = ChessClock(60_000)
    assert clock.average_move_ms(WHITE) == 0
    clock.press(1_000)
    clock.press(500)
    clock.press(2_001)
    assert clock.average_move_ms(WHITE) == 1_500
    assert clock.average_move_ms(BLACK) == 500


def test_clocks_do_not_share_state():
    first = ChessClock(60_000)
    second = ChessClock(60_000)
    first.press(5_000)
    assert second.remaining[WHITE] == 60_000
    assert second.moves[WHITE] == 0
