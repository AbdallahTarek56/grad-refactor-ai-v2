from datetime import date
from decimal import Decimal

from claims.assessment import assess, needs_investigation, payable_amount
from claims.intake import ClaimStatus, Loss
from conftest import make_policy


def test_payable_takes_off_the_deductible():
    policy = make_policy()
    assert payable_amount(Decimal("1000"), policy) == Decimal("750")
    assert payable_amount(Decimal("100"), policy) == Decimal("0")


def test_assess_approves(desk, book):
    claim = desk.report("P-1", Loss(date(2025, 4, 2), Decimal("3000"), "storm"), date(2025, 4, 3), [])
    decision = assess(claim, book.get("P-1"), Decimal("2000"))
    assert decision.approved
    assert decision.amount == Decimal("1750")
    assert claim.status is ClaimStatus.APPROVED


def test_assess_declines_excluded_cause(desk, book):
    claim = desk.report("P-1", Loss(date(2025, 4, 2), Decimal("3000"), "Wear and tear on roof"), date(2025, 4, 3), [])
    decision = assess(claim, book.get("P-1"))
    assert not decision.approved
    assert claim.status is ClaimStatus.DECLINED


def test_new_policy_is_investigated(desk, book):
    claim = desk.report("P-1", Loss(date(2025, 1, 20), Decimal("800"), "theft"), date(2025, 1, 21), [])
    assert needs_investigation(claim, book.get("P-1"), [claim])
