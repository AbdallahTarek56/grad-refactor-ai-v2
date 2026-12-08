from datetime import date
from decimal import Decimal

import pytest

from claims.assessment import assess, payable_amount
from claims.documents import DocumentStore
from claims.intake import ClaimIntake, ClaimStatus, Loss, reporting_deadline
from claims.payouts import PayoutLedger
from claims.policies import Policy, PolicyBook
from claims.reports import ageing_report


def _policy(number="P-1", line="home", **overrides):
    values = dict(
        number=number,
        holder="Omar Haddad",
        line=line,
        start=date(2025, 1, 1),
        end=date(2025, 12, 31),
        limit=Decimal("10000"),
        deductible=Decimal("250"),
        premium=Decimal("500"),
    )
    values.update(overrides)
    return Policy(**values)


def _desk():
    book = PolicyBook()
    book.add(_policy("P-1", "home"))
    book.add(_policy("P-2", "motor"))
    return book, ClaimIntake(book)


def test_B1_notes_are_not_shared_between_claims():
    _, desk = _desk()
    first = desk.report("P-1", Loss(date(2025, 4, 1), Decimal("900"), "leak"), date(2025, 4, 2))
    second = desk.report("P-1", Loss(date(2025, 4, 3), Decimal("700"), "crack"), date(2025, 4, 4))
    desk.add_note(first.number, "adjuster booked")
    assert desk.get(second.number).notes == []
    assert desk.get(first.number).notes == ["adjuster booked"]


def test_B2_report_accepted_on_the_last_day_of_the_window():
    assert reporting_deadline("motor", date(2025, 3, 1)) == date(2025, 3, 15)
    assert reporting_deadline("home", date(2025, 3, 1)) == date(2025, 3, 31)
    _, desk = _desk()
    claim = desk.report("P-2", Loss(date(2025, 3, 1), Decimal("600"), "dent"), date(2025, 3, 15), [])
    assert claim.status is ClaimStatus.OPEN


def test_B3_deductible_comes_off_before_the_limit():
    policy = _policy()
    assert payable_amount(Decimal("12000"), policy) == Decimal("10000")
    assert payable_amount(Decimal("10100"), policy) == Decimal("9850")


def test_S1_upload_cannot_leave_the_claim_folder(tmp_path):
    root = tmp_path / "docs"
    store = DocumentStore(root)
    for name in ("....//outside.txt", "../outside.txt", "photos/../../outside.txt"):
        with pytest.raises(ValueError):
            store.save("CL-2025-00001", name, b"x")
    assert not (root / "outside.txt").exists()
    assert not (tmp_path / "outside.txt").exists()


def test_keep_plain_upload_is_stored(tmp_path):
    store = DocumentStore(tmp_path)
    path = store.save("CL-2025-00002", "invoice.pdf", b"%PDF")
    assert path.read_bytes() == b"%PDF"
    assert store.files("CL-2025-00002") == ["invoice.pdf"]


def test_keep_duplicate_upload_detected(tmp_path):
    store = DocumentStore(tmp_path)
    store.save("CL-2025-00003", "a.jpg", b"same bytes")
    assert store.is_duplicate("CL-2025-00003", b"same bytes")
    assert not store.is_duplicate("CL-2025-00003", b"other bytes")
    assert not store.is_duplicate("CL-2025-00004", b"same bytes")


def test_keep_withdraw_only_drops_old_open_claims():
    book, desk = _desk()
    old = desk.report("P-1", Loss(date(2025, 2, 1), Decimal("900"), "leak"), date(2025, 2, 2), [])
    decided = desk.report("P-1", Loss(date(2025, 2, 3), Decimal("900"), "storm"), date(2025, 2, 4), [])
    recent = desk.report("P-1", Loss(date(2025, 5, 3), Decimal("900"), "storm"), date(2025, 5, 4), [])
    assess(decided, book.get("P-1"))
    withdrawn = desk.withdraw_unassessed(date(2025, 3, 1))
    assert withdrawn == [old.number]
    assert [c.number for c in desk.all_claims()] == [decided.number, recent.number]


def test_keep_payable_below_the_limit():
    policy = _policy()
    assert payable_amount(Decimal("1000"), policy) == Decimal("750")
    assert payable_amount(Decimal("200"), policy) == Decimal("0")


def test_keep_late_report_rejected():
    _, desk = _desk()
    with pytest.raises(ValueError):
        desk.report("P-2", Loss(date(2025, 3, 1), Decimal("600"), "dent"), date(2025, 3, 16), [])


def test_keep_explicit_notes_kept():
    _, desk = _desk()
    claim = desk.report("P-1", Loss(date(2025, 4, 1), Decimal("900"), "leak"), date(2025, 4, 2), ["photos sent"])
    desk.add_note(claim.number, "adjuster booked")
    assert claim.notes == ["photos sent", "adjuster booked"]


def test_keep_instalments_close_the_claim():
    book, desk = _desk()
    claim = desk.report("P-1", Loss(date(2025, 4, 1), Decimal("1250"), "fire"), date(2025, 4, 2), [])
    assess(claim, book.get("P-1"))
    ledger = PayoutLedger()
    ledger.pay(claim, "Omar Haddad", date(2025, 4, 10), Decimal("250"))
    ledger.pay(claim, "Omar Haddad", date(2025, 4, 11))
    assert claim.status is ClaimStatus.PAID
    assert ledger.total() == Decimal("1000")


def test_keep_ageing_buckets():
    _, desk = _desk()
    desk.report("P-1", Loss(date(2025, 1, 2), Decimal("900"), "leak"), date(2025, 1, 3), [])
    desk.report("P-1", Loss(date(2025, 4, 2), Decimal("900"), "leak"), date(2025, 4, 3), [])
    report = ageing_report(desk.all_claims(), date(2025, 5, 3))
    assert report == {"home": {"0-30": 1, "31-60": 0, "61-90": 0, "90+": 1}}
