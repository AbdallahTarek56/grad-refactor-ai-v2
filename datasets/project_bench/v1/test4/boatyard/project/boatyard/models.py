"""Owners, boats and winter storage berths."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Owner:
    """A boat owner and how to reach them."""

    owner_id: str
    name: str
    email: str


@dataclass(frozen=True)
class Boat:
    """A boat kept at the yard.

    ``length_m`` is the length overall and ``beam_m`` the widest point, both in
    metres. ``weight_t`` is the lifting weight in tonnes, which the travel lift
    must be able to carry.
    """

    boat_id: str
    name: str
    owner_id: str
    length_m: float
    beam_m: float
    weight_t: float


@dataclass(frozen=True)
class Berth:
    """A marked-out storage berth on the hard-standing.

    ``length_m`` runs along the row and ``width_m`` across it.
    """

    berth_id: str
    length_m: float
    width_m: float
    covered: bool = False

    @property
    def area_m2(self) -> float:
        """Ground area of the berth in square metres."""
        return self.length_m * self.width_m
