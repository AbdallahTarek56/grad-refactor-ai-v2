from datetime import date
from decimal import Decimal

import pytest

from claims.intake import ClaimStatus, Loss, reporting_deadline


def test_report_opens_a_numbered_claim(desk):
    claim = desk.report("P-1", Loss(date(2025, 3, 2), Decimal("900"), " burst pipe "), date(2025, 3, 4), ["call back"])
    assert claim.number == "CL-2025-00001"
    assert claim.status is ClaimStatus.OPEN
    assert claim.description == "burst pipe"
    assert claim.fast_track


def test_deadline_is_after_the_loss():
    assert reporting_deadline("home", date(2025, 3, 1)) > date(2025, 3, 25)


def test_late_report_rejected(desk):
    with pytest.raises(ValueError):
        desk.report("P-2", Loss(date(2025, 3, 1), Decimal("500"), "dent"), date(2025, 4, 20), [])


def test_loss_outside_cover_rejected(desk):
    with pytest.raises(ValueError):
        desk.report("P-1", Loss(date(2026, 2, 1), Decimal("500"), "flood"), date(2026, 2, 2), [])


def test_note_added(desk):
    claim = desk.report("P-1", Loss(date(2025, 3, 2), Decimal("900"), "leak"), date(2025, 3, 3), [])
    desk.add_note(claim.number, "plumber invoice requested")
    assert desk.get(claim.number).notes == ["plumber invoice requested"]


def test_for_policy(desk):
    desk.report("P-1", Loss(date(2025, 3, 2), Decimal("900"), "leak"), date(2025, 3, 3), [])
    desk.report("P-2", Loss(date(2025, 3, 2), Decimal("700"), "dent"), date(2025, 3, 3), [])
    assert [c.policy_number for c in desk.for_policy("P-2")] == ["P-2"]
