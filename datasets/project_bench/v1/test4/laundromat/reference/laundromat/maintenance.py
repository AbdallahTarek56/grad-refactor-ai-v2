"""Maintenance log: faults, services and repairs per machine, with photos."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from laundromat import machines

FAULT = "fault"
SERVICE = "service"
REPAIR = "repair"
ENTRY_KINDS = frozenset({FAULT, SERVICE, REPAIR})

SERVICE_INTERVAL_CYCLES = 500
PHOTO_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})


@dataclass(frozen=True)
class LogEntry:
    """One line of the maintenance log. Cost is in euro cents."""

    machine_id: str
    kind: str
    note: str
    at: datetime
    cost: int = 0


class MaintenanceLog:
    """Faults, services and repairs of every machine in the chain."""

    def __init__(self, attachments_dir: Path) -> None:
        self.attachments_dir = attachments_dir
        self._entries: list[LogEntry] = []

    def add_entry(
        self,
        machine_id: str,
        kind: str,
        note: str,
        at: datetime | None = None,
        cost: int = 0,
    ) -> LogEntry:
        """Append an entry; at defaults to now."""
        if kind not in ENTRY_KINDS:
            raise ValueError(f"unknown entry kind {kind!r}")
        if cost < 0:
            raise ValueError("cost cannot be negative")
        entry = LogEntry(machine_id, kind, note, at or datetime.now(), cost)
        self._entries.append(entry)
        return entry

    def entries_for(self, machine_id: str) -> list[LogEntry]:
        """A machine's entries, oldest first."""
        own = [entry for entry in self._entries if entry.machine_id == machine_id]
        return sorted(own, key=lambda entry: entry.at)

    def costs_by_machine(self, start: date, end: date) -> dict[str, int]:
        """Total cost per machine of the entries dated from start to end, inclusive."""
        costs: dict[str, int] = {}
        for entry in self._entries:
            if entry.cost and start <= entry.at.date() <= end:
                costs[entry.machine_id] = costs.get(entry.machine_id, 0) + entry.cost
        return costs

    def attach_photo(self, machine_id: str, filename: str, data: bytes) -> Path:
        """Save a technician's photo in the machine's folder under attachments_dir.

        Only .jpg, .jpeg and .png files are accepted. Returns the saved path.
        """
        if Path(filename).suffix.lower() not in PHOTO_SUFFIXES:
            raise ValueError(f"not a photo: {filename}")
        folder = self.attachments_dir / machine_id
        target = folder / filename
        if target.resolve().parent != folder.resolve():
            raise ValueError(f"photo name must be a plain file name: {filename}")
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def record_service(self, machine: machines.Machine, note: str, cost: int = 0) -> LogEntry:
        """Log a periodic service and restart the machine's service counter."""
        entry = self.add_entry(machine.machine_id, SERVICE, note, cost=cost)
        machine.cycles_since_service = 0
        return entry

    def return_to_service(self, machine: machines.Machine, note: str, cost: int = 0) -> LogEntry:
        """Log the repair of an out-of-service machine and make it idle again."""
        if machine.state is not machines.MachineState.OUT_OF_SERVICE:
            raise ValueError(f"machine {machine.machine_id} is not out of service")
        machine.state = machines.MachineState.IDLE
        machine.fault_count = 0
        return self.add_entry(machine.machine_id, REPAIR, note, cost=cost)


def machines_due_for_service(fleet_machines: list[machines.Machine], skip: list[str] | None = None) -> list[str]:
    """Ids of the machines due for their periodic service, in the given order.

    A machine is due once it has run SERVICE_INTERVAL_CYCLES cycles since its
    last service. Ids listed in skip are left out, and so is any machine that
    is running right now; it shows up again on a later call once it is idle.
    """
    excluded = set(skip or ())
    for machine in fleet_machines:
        if machine.state is machines.MachineState.RUNNING:
            excluded.add(machine.machine_id)
    return [
        machine.machine_id
        for machine in fleet_machines
        if machine.cycles_since_service >= SERVICE_INTERVAL_CYCLES and machine.machine_id not in excluded
    ]
