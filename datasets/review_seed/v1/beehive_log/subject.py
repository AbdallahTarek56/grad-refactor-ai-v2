"""Beehive inspection log: parse field notes, track hives and raise colony warnings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

MITE_THRESHOLD = 3.0  # mites per 100 bees
SWARM_MONTHS = (4, 5, 6)
YES = {"y", "yes", "true", "1"}
NO = {"n", "no", "false", "0"}


@dataclass(frozen=True)
class Inspection:
    hive: str
    on: date
    brood_frames: int
    honey_frames: int
    queen_seen: bool
    eggs_seen: bool
    mites_per_100: float | None = None
    temper: int = 3


def _flag(text: str) -> bool:
    value = text.lower()
    if value in YES:
        return True
    if value in NO:
        return False
    raise ValueError(f"not a yes/no value: {text!r}")


def parse_notes(hive: str, on: date, notes: str) -> Inspection:
    """Build an Inspection from notes like "brood=6 honey=3 queen=y eggs=n mites=2.5 temper=4".

    Keys are case-insensitive and may appear in any order. brood, honey, queen
    and eggs are required; mites is optional and temper defaults to 3. temper
    must be 1..5 and frame counts 0..20 (inclusive). Missing keys, unknown keys,
    bad numbers and bad yes/no values raise ValueError.
    """
    fields: dict[str, str] = {}
    for token in notes.split():
        key, sep, value = token.partition("=")
        if not sep or not value:
            raise ValueError(f"bad token: {token!r}")
        fields[key.lower()] = value
    unknown = set(fields) - {"brood", "honey", "queen", "eggs", "mites", "temper"}
    if unknown:
        raise ValueError(f"unknown keys: {sorted(unknown)}")
    try:
        brood, honey = int(fields["brood"]), int(fields["honey"])
        queen, eggs = _flag(fields["queen"]), _flag(fields["eggs"])
    except KeyError as missing:
        raise ValueError(f"missing key: {missing}") from None
    mites = float(fields["mites"]) if "mites" in fields else None
    temper = int(fields.get("temper", "3"))
    if not 0 <= brood <= 20 or not 0 <= honey <= 20:
        raise ValueError("frame counts must be 0..20")
    if not 1 <= temper <= 5:
        raise ValueError("temper must be 1..5")
    return Inspection(hive, on, brood, honey, queen, eggs, mites, temper)


def needs_mite_treatment(inspection: Inspection, threshold: float = MITE_THRESHOLD) -> bool:
    """Return True when the mite count is at or above threshold; False when no count was taken."""
    return inspection.mites_per_100 is not None and inspection.mites_per_100 >= threshold


def swarm_risk(inspection: Inspection) -> bool:
    """Return True in April to June when brood frames are at least 8 and honey frames at least 4."""
    return (
        inspection.on.month in SWARM_MONTHS
        and inspection.brood_frames >= 8
        and inspection.honey_frames >= 4
    )


def next_inspection(last: date) -> date:
    """Return the next inspection date: 7 days after `last` in swarm months (April-June), 14 days otherwise."""
    return last + timedelta(days=7 if last.month in SWARM_MONTHS else 14)


class Apiary:
    """All inspections, grouped by hive name (case-insensitive)."""

    def __init__(self) -> None:
        self.log: dict[str, list[Inspection]] = {}

    def add(self, inspection: Inspection) -> int:
        """Store an inspection and return how many the hive now has.

        A second inspection of the same hive on the same date raises ValueError.
        The hive's list is kept in date order.
        """
        key = inspection.hive.lower()
        entries = self.log.setdefault(key, [])
        if any(e.on == inspection.on for e in entries):
            raise ValueError(f"{inspection.hive} already inspected on {inspection.on}")
        entries.append(inspection)
        entries.sort(key=lambda e: e.on)
        return len(entries)

    def latest(self, hive: str) -> Inspection:
        """Return the most recent inspection of a hive; KeyError when it has none."""
        entries = self.log.get(hive.lower())
        if not entries:
            raise KeyError(hive)
        return entries[-1]

    def possibly_queenless(self, hive: str, checks: int = 2) -> bool:
        """Return True when the last `checks` inspections all saw neither queen nor eggs.

        A hive with fewer than `checks` inspections returns False.
        """
        entries = self.log.get(hive.lower(), [])
        if len(entries) < checks:
            return False
        return all(not e.queen_seen and not e.eggs_seen for e in entries[-checks:])

    def overdue(self, today: date) -> list[str]:
        """Return lower-cased hive names, sorted, whose next inspection date is before `today` (due today is not overdue)."""
        return sorted(name for name, entries in self.log.items() if next_inspection(entries[-1].on) < today)

    def strength_ranking(self) -> list[tuple[str, int]]:
        """Return (lower-cased hive, brood + honey frames of its latest inspection), strongest first, ties by name."""
        scores = [(name, e[-1].brood_frames + e[-1].honey_frames) for name, e in self.log.items() if e]
        return sorted(scores, key=lambda item: (-item[1], item[0]))
