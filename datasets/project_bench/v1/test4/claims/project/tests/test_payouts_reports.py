from datetime import date
from decimal import Decimal

import pytest

from claims.assessment import assess
from claims.documents import DocumentStore
from claims.intake import ClaimStatus, Loss
from claims.payouts import PayoutLedger
from claims.reports import ageing_report, loss_ratio, payment_rows, status_counts


def approved_claim(desk, book):
    claim = desk.report("P-1", Loss(date(2025, 5, 2), Decimal("1250"), "fire"), date(2025, 5, 3), [])
    assess(claim, book.get("P-1"))
    return claim


def test_pay_in_instalments(desk, book):
    claim = approved_claim(desk, book)
    ledger = PayoutLedger()
    first = ledger.pay(claim, "Nadia Farouk", date(2025, 5, 10), Decimal("400"))
    assert first.reference == f"{claim.number}/1"
    assert claim.status is ClaimStatus.APPROVED
    ledger.pay(claim, "Nadia Farouk", date(2025, 5, 20))
    assert ledger.paid_on_claim(claim.number) == Decimal("1000")
    assert claim.status is ClaimStatus.PAID


def test_overpayment_rejected(desk, book):
    claim = approved_claim(desk, book)
    with pytest.raises(ValueError):
        PayoutLedger().pay(claim, "x", date(2025, 5, 10), Decimal("5000"))


def test_reports(desk, book):
    claim = approved_claim(desk, book)
    ledger = PayoutLedger()
    ledger.pay(claim, "Nadia Farouk", date(2025, 5, 10))
    assert status_counts(desk.all_claims())["paid"] == 1
    assert loss_ratio(book.all(), desk.all_claims(), ledger)["home"] == Decimal("166.67")
    rows = payment_rows(ledger, date(2025, 5, 1), date(2025, 5, 31))
    assert rows[1][3] == "1000.00"


def test_ageing(desk):
    desk.report("P-1", Loss(date(2025, 5, 2), Decimal("1250"), "fire"), date(2025, 5, 3), [])
    desk.report("P-2", Loss(date(2025, 5, 2), Decimal("700"), "dent"), date(2025, 5, 3), [])
    report = ageing_report(desk.all_claims(), date(2025, 6, 20))
    assert report["home"]["31-60"] == 1
    assert report["motor"]["0-30"] == 0


def test_documents(tmp_path):
    store = DocumentStore(tmp_path)
    path = store.save("CL-2025-00001", "photo.jpg", b"jpeg")
    assert path.read_bytes() == b"jpeg"
    assert store.files("CL-2025-00001") == ["photo.jpg"]
    assert store.size("CL-2025-00001") == 4
