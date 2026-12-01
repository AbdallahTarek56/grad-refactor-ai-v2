from datetime import date
from decimal import Decimal

import pytest

from boatyard.invoicing import build_invoice, invoice_number, is_overdue, storage_line
from boatyard.models import Boat, Owner
from boatyard.repairs import (
    PartLine,
    RepairError,
    add_part,
    billable_hours,
    complete,
    estimate,
    log_labour,
    open_job,
)

OWNER = Owner("O1", "Ann Lee", "ann@example.org")
BOAT = Boat("B-7", "Kestrel", "O1", 8.5, 2.9, 4.0)


def impeller() -> PartLine:
    return PartLine("IMP-22", "Raw water impeller", 2, Decimal("31.50"))


def test_whole_and_half_hours_are_charged_as_worked():
    assert billable_hours(Decimal("2")) == Decimal("2")
    assert billable_hours(Decimal("2.5")) == Decimal("2.5")


def test_estimate_adds_parts_and_labour():
    job = open_job("J1", "B-7", "Service engine", [impeller()])
    log_labour(job, Decimal("1.5"))
    assert estimate(job) == Decimal("165.00")


def test_closed_job_cannot_take_more_parts():
    job = open_job("J1", "B-7", "Antifoul", [])
    complete(job)
    with pytest.raises(RepairError):
        add_part(job, impeller())


def test_invoice_totals_include_vat():
    job = open_job("J1", "B-7", "Service engine", [impeller()])
    log_labour(job, Decimal("1"))
    complete(job)
    invoice = build_invoice("BY-2026-00001", OWNER, date(2026, 3, 1), [job], storage_line(BOAT, 4))
    assert invoice.subtotal == Decimal("624.00")
    assert invoice.vat == Decimal("124.80")
    assert invoice.total == Decimal("748.80")
    assert job.status == "invoiced"


def test_unfinished_job_is_not_invoiced():
    job = open_job("J1", "B-7", "Antifoul", [])
    with pytest.raises(ValueError):
        build_invoice("BY-2026-00002", OWNER, date(2026, 3, 1), [job])


def test_covered_storage_costs_more():
    assert storage_line(BOAT, 2, covered=True).amount == Decimal("369.75")


def test_invoice_number_format():
    assert invoice_number(2026, 42) == "BY-2026-00042"


def test_overdue_after_terms():
    invoice = build_invoice("BY-2026-00003", OWNER, date(2026, 3, 1), [])
    assert not is_overdue(invoice, date(2026, 3, 31))
    assert is_overdue(invoice, date(2026, 4, 1))
