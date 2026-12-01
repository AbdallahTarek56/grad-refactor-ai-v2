"""Repair jobs: the parts fitted and the labour logged against a boat."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

STATUSES = ("open", "in_progress", "done", "invoiced")
CLOSED = ("done", "invoiced")


class RepairError(Exception):
    """Raised when a job is changed in a way its status does not allow."""


@dataclass(frozen=True)
class PartLine:
    """A part fitted during a job, at the price charged to the owner."""

    part_no: str
    description: str
    quantity: int
    unit_price: Decimal

    @property
    def total(self) -> Decimal:
        """Price of the line before VAT."""
        return self.unit_price * self.quantity


@dataclass
class RepairJob:
    """Work done on one boat, from the owner's request to the invoice."""

    job_id: str
    boat_id: str
    description: str
    parts: list[PartLine]
    labour_hours: Decimal = Decimal("0")
    status: str = "open"


def open_job(
    job_id: str, boat_id: str, description: str, parts: list[PartLine] | None = None
) -> RepairJob:
    """Open a repair job for a boat, with any parts already set aside for it."""
    if not description.strip():
        raise RepairError("a job needs a description")
    return RepairJob(job_id, boat_id, description, list(parts) if parts else [])


def add_part(job: RepairJob, line: PartLine) -> None:
    """Record a part fitted to the boat as part of the job."""
    if job.status in CLOSED:
        raise RepairError(f"job {job.job_id} is {job.status}")
    if line.quantity <= 0:
        raise RepairError("part quantity must be positive")
    job.parts.append(line)
    job.status = "in_progress"


def log_labour(job: RepairJob, hours: Decimal) -> None:
    """Add time worked on the job, in hours."""
    if job.status in CLOSED:
        raise RepairError(f"job {job.job_id} is {job.status}")
    if hours <= 0:
        raise RepairError("logged hours must be positive")
    job.labour_hours += hours
    job.status = "in_progress"


def complete(job: RepairJob) -> None:
    """Mark the work as finished so the job can be invoiced."""
    if job.status == "invoiced":
        raise RepairError(f"job {job.job_id} is already invoiced")
    job.status = "done"


def billable_hours(hours: Decimal) -> Decimal:
    """Hours charged for the time worked.

    Labour is charged in started quarter hours: 1 h 05 min of work is charged
    as 1.25 h, and exactly 1.5 h stays 1.5 h.
    """
    quarters = (hours * 4).quantize(Decimal("1"), rounding=ROUND_CEILING)
    return quarters / 4


def parts_total(job: RepairJob) -> Decimal:
    """Price of all the parts on the job before VAT."""
    return sum((line.total for line in job.parts), Decimal("0"))


def estimate(job: RepairJob) -> Decimal:
    """What the job comes to so far, before VAT, for quoting to the owner."""
    labour = billable_hours(job.labour_hours) * Decimal("68.00")
    return (parts_total(job) + labour).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
