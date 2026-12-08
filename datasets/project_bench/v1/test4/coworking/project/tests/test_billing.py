import csv
from datetime import date, datetime
from decimal import Decimal

import pytest

from coworking.invoices import InvoiceLine
from coworking.reports import occupancy, outstanding, plan_mix, revenue_by_month


def test_totals_without_discount(invoices):
    invoice = invoices.create(
        "m9", date(2025, 6, 1), [InvoiceLine("Room hours", Decimal("100")), InvoiceLine("Day pass", Decimal("50"))]
    )
    assert invoice.totals() == (Decimal("150"), Decimal("0.00"), Decimal("30.00"), Decimal("180.00"))


def test_numbering_restarts_each_month(invoices):
    line = [InvoiceLine("Day pass", Decimal("20"))]
    assert invoices.create("m9", date(2025, 6, 3), line).number == "INV-202506-0001"
    assert invoices.create("m9", date(2025, 6, 9), line).number == "INV-202506-0002"
    assert invoices.create("m9", date(2025, 7, 1), line).number == "INV-202507-0001"


def test_bad_invoices_rejected(invoices):
    with pytest.raises(ValueError):
        invoices.create("m9", date(2025, 6, 3), [])
    with pytest.raises(ValueError):
        invoices.create("m9", date(2025, 6, 3), [InvoiceLine("x", Decimal("1"))], Decimal("1"))


def test_overdue_and_standing(members, invoices):
    assert members.in_good_standing("m1", invoices, date(2025, 4, 30))
    assert not members.in_good_standing("m1", invoices, date(2025, 5, 1))
    invoices.mark_paid(invoices.for_member("m1")[0].number)
    assert members.in_good_standing("m1", invoices, date(2025, 5, 1))


@pytest.mark.usefixtures("members")
def test_export(invoices, tmp_path):
    target = tmp_path / "invoices.csv"
    assert invoices.export_csv(target) == 2
    with target.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert rows[1][3] == "90.00"
    assert not (tmp_path / "invoices.csv.part").exists()


def test_reports(calendar, invoices, members):
    calendar.book("m1", "R-OAK", datetime(2025, 5, 12, 9), datetime(2025, 5, 12, 12))
    assert occupancy(calendar, ["R-OAK", "R-ELM"], date(2025, 5, 12)) == {
        "R-OAK": Decimal("20.0"),
        "R-ELM": Decimal("0.0"),
    }
    assert revenue_by_month(invoices) == {"2025-04": Decimal("474.00")}
    assert outstanding(invoices) == Decimal("474.00")
    assert plan_mix(members) == {"flex": 1, "resident": 1}
