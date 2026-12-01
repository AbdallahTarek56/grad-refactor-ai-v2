"""Washers and dryers installed in the stores, and their current state."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from laundromat import maintenance

FAULTS_BEFORE_SHUTDOWN = 3


class MachineKind(Enum):
    """What a machine does."""

    WASHER = "washer"
    DRYER = "dryer"


class MachineState(Enum):
    """Where a machine is in its life cycle."""

    IDLE = "idle"
    RUNNING = "running"
    OUT_OF_SERVICE = "out_of_service"


@dataclass
class Machine:
    """One washer or dryer in one store."""

    machine_id: str
    store: str
    kind: MachineKind
    capacity_kg: int
    state: MachineState = MachineState.IDLE
    fault_count: int = 0
    cycles_since_service: int = 0

    def start(self) -> None:
        """Start a cycle. Only an idle machine can start."""
        if self.state is not MachineState.IDLE:
            raise RuntimeError(f"machine {self.machine_id} is {self.state.value}")
        self.state = MachineState.RUNNING
        self.cycles_since_service += 1

    def finish(self) -> None:
        """Mark the running cycle as done; the machine becomes idle again."""
        if self.state is MachineState.RUNNING:
            self.state = MachineState.IDLE

    def report_fault(self, log: maintenance.MaintenanceLog, note: str) -> None:
        """Record a fault in the maintenance log.

        After FAULTS_BEFORE_SHUTDOWN faults the machine is taken out of service
        until a technician returns it.
        """
        self.fault_count += 1
        log.add_entry(self.machine_id, maintenance.FAULT, note)
        if self.fault_count >= FAULTS_BEFORE_SHUTDOWN:
            self.state = MachineState.OUT_OF_SERVICE


class Fleet:
    """All machines of the chain, by machine id."""

    def __init__(self) -> None:
        self._machines: dict[str, Machine] = {}

    def add(self, machine: Machine) -> None:
        """Register a new machine; ids are unique across the chain."""
        if machine.machine_id in self._machines:
            raise ValueError(f"duplicate machine id {machine.machine_id}")
        self._machines[machine.machine_id] = machine

    def get(self, machine_id: str) -> Machine:
        """Return a machine, raising KeyError for an unknown id."""
        return self._machines[machine_id]

    def all(self) -> list[Machine]:
        """Every machine, ordered by id."""
        return [self._machines[key] for key in sorted(self._machines)]

    def available(self, store: str, kind: MachineKind, min_capacity_kg: int = 0) -> list[Machine]:
        """Idle machines of one kind in a store, smallest drum first."""
        found = [
            machine
            for machine in self._machines.values()
            if machine.store == store
            and machine.kind is kind
            and machine.state is MachineState.IDLE
            and machine.capacity_kg >= min_capacity_kg
        ]
        return sorted(found, key=lambda machine: (machine.capacity_kg, machine.machine_id))

    def retire_store(self, store: str) -> list[Machine]:
        """Remove every machine of a closing store and return them."""
        removed: list[Machine] = []
        for machine_id, machine in list(self._machines.items()):
            if machine.store == store:
                removed.append(self._machines.pop(machine_id))
        return removed
