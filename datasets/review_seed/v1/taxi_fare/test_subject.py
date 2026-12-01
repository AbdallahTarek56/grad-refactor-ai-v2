from datetime import datetime, time

import pytest

from subject import (
    Tariff,
    TripMeter,
    fare,
    is_night,
    round_to_step,
    split_fare,
    waiting_charge,
)


def at(hour, minute=0):
    return datetime(2026, 2, 10, hour, minute)


NOON = at(12)
LATE = at(23)


def test_is_night_wrapping_window_edges():
    assert is_night(at(22, 0)) is True
    assert is_night(at(21, 59)) is False
    assert is_night(at(5, 59)) is True
    assert is_night(at(6, 0)) is False
    assert is_night(at(0, 0)) is True


def test_is_night_plain_window():
    t = Tariff(night_start=time(1, 0), night_end=time(5, 0))
    assert is_night(at(1, 0), t) is True
    assert is_night(at(5, 0), t) is False
    assert is_night(at(0, 59), t) is False
    assert is_night(at(23, 0), t) is False


def test_round_to_step_half_up():
    assert round_to_step(12.375) == 12.4
    assert round_to_step(12.374) == 12.35
    assert round_to_step(12.325) == 12.35
    assert round_to_step(3.45, 0.1) == 3.5


def test_round_to_step_bad_step():
    with pytest.raises(ValueError):
        round_to_step(1.0, 0)
    with pytest.raises(ValueError):
        round_to_step(1.0, -0.05)


def test_waiting_charge_free_minutes_inclusive():
    assert waiting_charge(3) == 0.0
    assert waiting_charge(3.5) == 0.2
    assert waiting_charge(10) == 2.8
    assert waiting_charge(0) == 0.0


def test_waiting_charge_custom_and_negative():
    assert waiting_charge(2, Tariff(free_wait_minutes=0, per_wait_minute=0.5)) == 1.0
    with pytest.raises(ValueError):
        waiting_charge(-1)


def test_fare_day():
    assert fare(10, 5, NOON) == 22.3
    assert fare(5, 10, NOON) == 15.3


def test_fare_night_surcharge():
    assert fare(10, 5, LATE) == 27.9
    assert fare(10, 5, at(6, 0)) == 22.3
    assert fare(10, 5, at(5, 59)) == 27.9


def test_fare_minimum_applies_after_surcharge():
    assert fare(1, 0, NOON) == 7.0
    assert fare(1, 0, LATE) == 7.0
    assert fare(2, 0, NOON) == 7.1
    assert fare(2, 0, LATE) == 8.9


def test_fare_airport_fee_not_surcharged():
    assert fare(1, 0, NOON, airport=True) == 12.0
    assert fare(10, 5, LATE, airport=True) == 32.9


def test_fare_custom_tariff_and_negative_distance():
    t = Tariff(base_fare=2.0, per_km=1.0, minimum_fare=0, night_surcharge_pct=50)
    assert fare(3, 0, LATE, t) == 7.5
    with pytest.raises(ValueError):
        fare(-0.1, 0, NOON)


def test_split_fare_cents_add_up():
    assert split_fare(10, 3) == [3.34, 3.33, 3.33]
    assert split_fare(27.9, 2) == [13.95, 13.95]
    assert split_fare(0.05, 2) == [0.03, 0.02]
    assert split_fare(7.0, 1) == [7.0]


def test_split_fare_bad_people():
    with pytest.raises(ValueError):
        split_fare(10, 0)


def test_meter_accumulates():
    meter = TripMeter(NOON)
    assert meter.drive(4) == 4
    assert meter.drive(6) == 10
    assert meter.wait(2) == 2
    assert meter.wait(3) == 5
    assert meter.current_fare() == 22.3


def test_meter_stop_then_locked():
    meter = TripMeter(LATE)
    meter.drive(10)
    meter.wait(5)
    assert meter.stop() == 27.9
    assert meter.stopped is True
    with pytest.raises(RuntimeError):
        meter.drive(1)
    with pytest.raises(RuntimeError):
        meter.wait(1)
    with pytest.raises(RuntimeError):
        meter.stop()
    assert meter.distance_km == 10


def test_meter_negative_inputs():
    meter = TripMeter(NOON)
    with pytest.raises(ValueError):
        meter.drive(-1)
    with pytest.raises(ValueError):
        meter.wait(-1)
    assert meter.distance_km == 0.0
    assert meter.wait_minutes == 0.0


def test_meter_starts_at_minimum():
    assert TripMeter(NOON).current_fare() == 7.0


def test_meters_do_not_share_state():
    a, b = TripMeter(NOON), TripMeter(NOON)
    a.drive(5)
    assert b.distance_km == 0.0
