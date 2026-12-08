from datetime import date

import pytest

from boatyard.haulout import HaulOutSchedule
from boatyard.models import Berth, Boat
from boatyard.storage import StorageError, StorageYard, berth_fits


def boat(boat_id: str, length: float = 9.0, beam: float = 3.0, weight: float = 6.0) -> Boat:
    return Boat(boat_id, f"Boat {boat_id}", "O1", length, beam, weight)


def yard() -> StorageYard:
    return StorageYard(
        [
            Berth("A01", 10.0, 3.5),
            Berth("A02", 12.0, 4.0),
            Berth("B01", 14.0, 4.5, covered=True),
        ]
    )


def test_berth_fits_a_boat_that_is_smaller_both_ways():
    assert berth_fits(Berth("A01", 10.0, 3.5), boat("X", 9.5, 3.2))


def test_berth_does_not_fit_a_boat_that_is_too_long():
    assert not berth_fits(Berth("A01", 10.0, 3.5), boat("X", 10.5, 3.2))


def test_assign_uses_the_smallest_berth_that_fits():
    y = yard()
    assert y.assign(boat("S1", 9.0, 3.0)) == "A01"
    assert y.assign(boat("S2", 11.0, 3.6)) == "A02"


def test_assign_covered_only_uses_covered_berths():
    y = yard()
    assert y.assign(boat("S1", 9.0, 3.0), covered=True) == "B01"


def test_boat_cannot_be_stored_twice():
    y = yard()
    y.assign(boat("S1"))
    with pytest.raises(StorageError):
        y.assign(boat("S1"))


def test_release_frees_the_berth():
    y = yard()
    y.assign(boat("S1"))
    assert y.release("S1") == "A01"
    assert y.berth_of("S1") is None
    assert y.boat_in("A01") is None


def test_release_launched_frees_berths_of_launched_boats():
    y = yard()
    schedule = HaulOutSchedule()
    first, second = boat("S1"), boat("S2", 11.0, 3.6)
    y.assign(first)
    y.assign(second)
    schedule.book(first, date(2026, 4, 6), "launch")
    assert y.release_launched(schedule, date(2026, 4, 6)) == ["A01"]
    assert y.boat_in("A02") == "S2"


def test_occupancy():
    y = yard()
    y.assign(boat("S1"))
    assert y.occupancy() == pytest.approx(1 / 3)
