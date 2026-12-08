"""Owner invoices for winter storage and repair work."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from boatyard.models import Boat, Owner
from boatyard.repairs import RepairJob, billable_hours

VAT_RATE = Decimal("0.20")
STORAGE_RATE_PER_M_MONTH = Decimal("14.50")
COVERED_SURCHARGE = Decimal("1.5")
PAYMENT_TERMS_DAYS = 30


def money(amount: Decimal) -> Decimal:
    """Round an amount to whole pence."""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class InvoiceLine:
    """One charge on an invoice."""

    description: str
    quantity: Decimal
    unit_price: Decimal

    @property
    def amount(self) -> Decimal:
        """Price of the line before VAT."""
        return money(self.quantity * self.unit_price)


@dataclass
class Invoice:
    """An invoice sent to a boat owner."""

    number: str
    owner: Owner
    issued: date
    lines: list[InvoiceLine] = field(default_factory=list)

    @property
    def subtotal(self) -> Decimal:
        """Sum of the lines before VAT."""
        return sum((line.amount for line in self.lines), Decimal("0"))

    @property
    def vat(self) -> Decimal:
        """VAT on the subtotal."""
        return money(self.subtotal * VAT_RATE)

    @property
    def total(self) -> Decimal:
        """Amount the owner has to pay."""
        return self.subtotal + self.vat


def invoice_number(year: int, sequence: int) -> str:
    """Invoice numbers look like BY-2025-00042."""
    if sequence < 1:
        raise ValueError("invoice sequence starts at 1")
    return f"BY-{year}-{sequence:05d}"


def storage_line(boat: Boat, months: int, *, covered: bool = False) -> InvoiceLine:
    """Winter storage, charged per metre of boat length per month.

    Covered berths cost one and a half times the open-yard rate.
    """
    if months < 1:
        raise ValueError("storage is charged for at least one month")
    rate = STORAGE_RATE_PER_M_MONTH * (COVERED_SURCHARGE if covered else Decimal("1"))
    metre_months = Decimal(str(boat.length_m)) * months
    where = "covered" if covered else "open yard"
    return InvoiceLine(f"Winter storage, {boat.name}, {months} months ({where})", metre_months, rate)


def job_lines(job: RepairJob) -> list[InvoiceLine]:
    """Invoice lines for the parts and labour of a repair job."""
    lines = [
        InvoiceLine(f"{part.description} ({part.part_no})", Decimal(part.quantity), part.unit_price)
        for part in job.parts
    ]
    if job.labour_hours:
        hours = billable_hours(job.labour_hours)
        lines.append(InvoiceLine(f"Labour: {job.description}", hours, Decimal("68.00")))
    return lines


def build_invoice(
    number: str,
    owner: Owner,
    issued: date,
    jobs: list[RepairJob],
    storage: InvoiceLine | None = None,
) -> Invoice:
    """Invoice an owner for finished repair jobs and, optionally, storage.

    Every job must be done; the jobs are marked as invoiced.
    """
    invoice = Invoice(number, owner, issued)
    for job in jobs:
        if job.status != "done":
            raise ValueError(f"job {job.job_id} is not finished")
        invoice.lines.extend(job_lines(job))
    if storage is not None:
        invoice.lines.append(storage)
    for job in jobs:
        job.status = "invoiced"
    return invoice


def is_overdue(invoice: Invoice, today: date) -> bool:
    """An invoice is overdue once the payment terms have passed since it was issued."""
    return (today - invoice.issued).days > PAYMENT_TERMS_DAYS
