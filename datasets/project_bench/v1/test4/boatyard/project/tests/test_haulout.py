from datetime import date

import pytest

from boatyard.haulout import HaulOutSchedule, SchedulingError, plan_spring_launch
from boatyard.models import Berth, Boat
from boatyard.storage import StorageYard

MONDAY = date(2026, 4, 6)
SATURDAY = date(2026, 4, 11)
SUNDAY = date(2026, 4, 12)


def boat(boat_id: str, weight: float = 6.0) -> Boat:
    return Boat(boat_id, f"Boat {boat_id}", "O1", 9.0, 3.0, weight)


def test_lift_is_closed_on_sunday():
    schedule = HaulOutSchedule()
    assert schedule.has_room(SATURDAY)
    assert not schedule.has_room(SUNDAY)


def test_day_fills_up():
    schedule = HaulOutSchedule(max_per_day=2)
    schedule.book(boat("A"), MONDAY, "haul")
    schedule.book(boat("B"), MONDAY, "haul")
    with pytest.raises(SchedulingError):
        schedule.book(boat("C"), MONDAY, "haul")


def test_heavy_boat_is_refused():
    with pytest.raises(SchedulingError):
        HaulOutSchedule(lift_capacity_t=20.0).book(boat("A", 25.0), MONDAY, "haul")


def test_cancel_removes_the_booking():
    schedule = HaulOutSchedule()
    schedule.book(boat("A"), MONDAY, "haul")
    schedule.cancel("A", MONDAY)
    assert schedule.bookings_on(MONDAY) == []


def test_launched_by_counts_only_launches_up_to_the_day():
    schedule = HaulOutSchedule()
    schedule.book(boat("A"), MONDAY, "launch")
    schedule.book(boat("B"), MONDAY, "haul")
    schedule.book(boat("C"), SATURDAY, "launch")
    assert schedule.launched_by(MONDAY) == {"A"}


def test_spring_launch_follows_berth_order_and_daily_limit():
    y = StorageYard([Berth("A01", 10, 3.5), Berth("A02", 10, 3.6), Berth("A03", 10, 3.7)])
    boats = [boat("Z"), boat("Y"), boat("X")]
    for b in boats:
        y.assign(b)
    schedule = HaulOutSchedule(max_per_day=2)
    planned = plan_spring_launch(schedule, y, boats, SATURDAY, date(2026, 4, 14))
    assert [(p.boat_id, p.day) for p in planned] == [
        ("Z", SATURDAY),
        ("Y", SATURDAY),
        ("X", date(2026, 4, 13)),
    ]
