"""Winter storage: which boat stands in which berth."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from boatyard import haulout
from boatyard.models import Berth, Boat


class StorageError(Exception):
    """Raised when a boat cannot be stored or released as asked."""


def berth_fits(berth: Berth, boat: Boat) -> bool:
    """Return True when the boat is no longer than the berth and no wider than it."""
    return boat.length_m <= berth.length_m and boat.beam_m <= berth.length_m


class StorageYard:
    """Berth assignments for one winter season."""

    def __init__(self, berths: Iterable[Berth]) -> None:
        self._berths = {berth.berth_id: berth for berth in berths}
        self._assignments: dict[str, str] = {}

    def berth_of(self, boat_id: str) -> str | None:
        """Return the id of the berth the boat is stored in, or None."""
        for berth_id, stored in self._assignments.items():
            if stored == boat_id:
                return berth_id
        return None

    def boat_in(self, berth_id: str) -> str | None:
        """Return the id of the boat stored in the berth, or None when it is empty."""
        if berth_id not in self._berths:
            raise StorageError(f"unknown berth {berth_id}")
        return self._assignments.get(berth_id)

    def free_berths(self) -> list[Berth]:
        """Return the empty berths, smallest first."""
        free = [
            berth
            for berth_id, berth in self._berths.items()
            if berth_id not in self._assignments
        ]
        return sorted(free, key=lambda berth: (berth.area_m2, berth.berth_id))

    def assign(self, boat: Boat, *, covered: bool = False) -> str:
        """Store the boat in the smallest free berth it fits in.

        With ``covered=True`` only covered berths are considered. Returns the
        id of the berth used.
        """
        if self.berth_of(boat.boat_id) is not None:
            raise StorageError(f"{boat.boat_id} is already stored")
        for berth in self.free_berths():
            if covered and not berth.covered:
                continue
            if berth_fits(berth, boat):
                self._assignments[berth.berth_id] = boat.boat_id
                return berth.berth_id
        raise StorageError(f"no free berth fits {boat.boat_id}")

    def release(self, boat_id: str) -> str:
        """Free the berth of a boat that leaves storage and return the berth id."""
        berth_id = self.berth_of(boat_id)
        if berth_id is None:
            raise StorageError(f"{boat_id} is not stored here")
        del self._assignments[berth_id]
        return berth_id

    def release_launched(self, schedule: haulout.HaulOutSchedule, day: date) -> list[str]:
        """Free the berth of every boat launched on or before ``day``.

        Returns the freed berth ids in order.
        """
        launched = schedule.launched_by(day)
        freed = []
        for berth_id in list(self._assignments):
            if self._assignments[berth_id] in launched:
                del self._assignments[berth_id]
                freed.append(berth_id)
        return sorted(freed)

    def occupancy(self) -> float:
        """Share of the berths in use, from 0.0 to 1.0."""
        if not self._berths:
            return 0.0
        return len(self._assignments) / len(self._berths)
