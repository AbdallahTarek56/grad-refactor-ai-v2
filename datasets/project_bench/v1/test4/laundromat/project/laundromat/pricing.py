"""Cycle prices. All amounts are in euro cents."""

from __future__ import annotations

from datetime import datetime, time

WASH_PROGRAMS: dict[str, int] = {
    "quick": 350,
    "normal": 450,
    "hot": 550,
    "duvet": 900,
}
LARGE_DRUM_KG = 12
LARGE_DRUM_SURCHARGE = 150

DRYER_BLOCK_MINUTES = 10
DRYER_BLOCK_PRICE = 100
DRYER_MAX_MINUTES = 90

OFF_PEAK_START = time(6, 0)
OFF_PEAK_END = time(10, 0)
OFF_PEAK_DISCOUNT_PERCENT = 20


def is_off_peak(started_at: datetime) -> bool:
    """Cycles started from 06:00 up to (not including) 10:00 are off-peak."""
    return OFF_PEAK_START <= started_at.time() < OFF_PEAK_END


def apply_off_peak(price: int, started_at: datetime) -> int:
    """Take the off-peak discount off a price; the discount is rounded down to whole cents."""
    if not is_off_peak(started_at):
        return price
    discount = price * OFF_PEAK_DISCOUNT_PERCENT // 100
    return price - discount


def wash_price(program: str, capacity_kg: int, started_at: datetime) -> int:
    """Price of one wash.

    Each program has a base price. Machines with a drum of LARGE_DRUM_KG or
    more cost LARGE_DRUM_SURCHARGE extra. The off-peak discount applies to
    the whole price.
    """
    if program not in WASH_PROGRAMS:
        raise ValueError(f"unknown wash program {program!r}")
    price = WASH_PROGRAMS[program]
    if capacity_kg >= LARGE_DRUM_KG:
        price += LARGE_DRUM_SURCHARGE
    return apply_off_peak(price, started_at)


def dryer_price(minutes: int, started_at: datetime) -> int:
    """Price of a drying session.

    Dryers are paid per started block of DRYER_BLOCK_MINUTES minutes, so a
    session of 11 minutes costs two blocks. Sessions run 1 to
    DRYER_MAX_MINUTES minutes.
    """
    if not 1 <= minutes <= DRYER_MAX_MINUTES:
        raise ValueError(f"drying time must be 1 to {DRYER_MAX_MINUTES} minutes")
    blocks = max(1, minutes // DRYER_BLOCK_MINUTES)
    return apply_off_peak(blocks * DRYER_BLOCK_PRICE, started_at)
