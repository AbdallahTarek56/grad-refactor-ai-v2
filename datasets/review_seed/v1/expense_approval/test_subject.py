from decimal import Decimal

import pytest

from subject import (
    Claim,
    Role,
    can_approve,
    cents,
    parse_role,
    reimbursable,
    required_role,
    summarize,
)


def D(text):
    return Decimal(text)


def test_cents_half_up():
    assert cents("1.005") == D("1.01")
    assert cents("1.004") == D("1.00")
    assert str(cents(3)) == "3.00"


def test_parse_role():
    assert parse_role(" manager ") is Role.MANAGER
    assert parse_role("CFO") is Role.CFO
    with pytest.raises(ValueError):
        parse_role("boss")


def test_reimbursable_caps():
    assert reimbursable("Meals", D("80")) == D("75.00")
    assert reimbursable("meals", D("75")) == D("75.00")
    assert reimbursable("meals", D("74.99")) == D("74.99")
    assert reimbursable(" LODGING ", D("251")) == D("250.00")
    assert reimbursable("travel", D("5000")) == D("5000.00")


def test_reimbursable_errors():
    with pytest.raises(KeyError):
        reimbursable("pets", D("10"))
    with pytest.raises(ValueError):
        reimbursable("meals", D("0"))
    with pytest.raises(ValueError):
        reimbursable("meals", D("-5"))


def test_can_approve_inclusive_limits():
    assert can_approve(Role.MANAGER, D("1000")) is True
    assert can_approve(Role.MANAGER, D("1000.01")) is False
    assert can_approve(Role.DIRECTOR, D("10000")) is True
    assert can_approve(Role.DIRECTOR, D("10000.01")) is False
    assert can_approve(Role.CFO, D("999999999")) is True
    assert can_approve(Role.EMPLOYEE, D("0.01")) is False


def test_required_role():
    assert required_role(D("0")) is Role.MANAGER
    assert required_role(D("1000")) is Role.MANAGER
    assert required_role(D("1000.01")) is Role.DIRECTOR
    assert required_role(D("10000")) is Role.DIRECTOR
    assert required_role(D("10000.01")) is Role.CFO


def test_add_line_returns_capped_amount():
    claim = Claim("Ann", Role.EMPLOYEE)
    assert claim.add_line("Meals", "100") == D("75.00")
    assert claim.lines[0].category == "meals"
    assert claim.lines[0].amount == D("100.00")


def test_receipt_threshold():
    claim = Claim("Ann", Role.EMPLOYEE)
    claim.add_line("meals", "25.00", has_receipt=False)
    with pytest.raises(ValueError):
        claim.add_line("meals", "25.01", has_receipt=False)
    claim.add_line("meals", "25.01", has_receipt=True)
    assert len(claim.lines) == 2


def test_totals():
    claim = Claim("Ann", Role.EMPLOYEE)
    assert claim.total_claimed() == D("0.00")
    assert claim.total_reimbursable() == D("0.00")
    claim.add_line("meals", "100")
    claim.add_line("lodging", "300")
    claim.add_line("travel", "400.5")
    assert claim.total_claimed() == D("800.50")
    assert claim.total_reimbursable() == D("725.50")


def test_manager_approves_employee_claim():
    claim = Claim("Ann", Role.EMPLOYEE)
    claim.add_line("travel", "500")
    assert claim.approve(" Bob ", Role.MANAGER) == D("500.00")
    assert claim.status == "approved"
    assert claim.decided_by == "Bob"


def test_cannot_approve_own_claim():
    claim = Claim("Ann", Role.MANAGER)
    claim.add_line("travel", "10")
    with pytest.raises(PermissionError):
        claim.approve(" ANN ", Role.CFO)
    assert claim.status == "open"


def test_approver_must_outrank():
    claim = Claim("Ann", Role.MANAGER)
    claim.add_line("travel", "10")
    with pytest.raises(PermissionError):
        claim.approve("Bob", Role.MANAGER)
    assert claim.approve("Cat", Role.DIRECTOR) == D("10.00")


def test_limit_boundary_for_approver():
    at_limit = Claim("Ann", Role.EMPLOYEE)
    at_limit.add_line("travel", "1000")
    assert at_limit.approve("Bob", Role.MANAGER) == D("1000.00")
    over = Claim("Ann", Role.EMPLOYEE)
    over.add_line("travel", "1000.01")
    with pytest.raises(PermissionError):
        over.approve("Bob", Role.MANAGER)
    assert over.status == "open"
    assert over.approve("Cat", Role.DIRECTOR) == D("1000.01")


def test_limit_uses_reimbursable_not_claimed():
    claim = Claim("Ann", Role.EMPLOYEE)
    for _ in range(4):
        claim.add_line("lodging", "300")
    assert claim.total_claimed() == D("1200.00")
    assert claim.approve("Bob", Role.MANAGER) == D("1000.00")


def test_cfo_claim_cannot_be_approved():
    claim = Claim("Zed", Role.CFO)
    claim.add_line("meals", "10")
    with pytest.raises(PermissionError):
        claim.approve("Yan", Role.CFO)


def test_approve_empty_claim():
    claim = Claim("Ann", Role.EMPLOYEE)
    with pytest.raises(ValueError):
        claim.approve("Bob", Role.MANAGER)


def test_reject_and_frozen_after_decision():
    claim = Claim("Ann", Role.EMPLOYEE)
    claim.add_line("meals", "10")
    with pytest.raises(ValueError):
        claim.reject("Bob", "   ")
    assert claim.status == "open"
    claim.reject(" Bob ", "  no receipt  ")
    assert (claim.status, claim.decided_by, claim.note) == ("rejected", "Bob", "no receipt")
    with pytest.raises(RuntimeError):
        claim.approve("Bob", Role.MANAGER)
    with pytest.raises(RuntimeError):
        claim.add_line("meals", "5")
    with pytest.raises(RuntimeError):
        claim.reject("Bob", "again")


def test_summarize():
    assert summarize([]) == {}
    a = Claim("A", Role.EMPLOYEE)
    a.add_line("meals", "100")
    a.approve("M", Role.MANAGER)
    b = Claim("B", Role.EMPLOYEE)
    b.add_line("travel", "40")
    c = Claim("C", Role.EMPLOYEE)
    c.add_line("supplies", "250")
    c.reject("M", "duplicate")
    d = Claim("D", Role.EMPLOYEE)
    d.add_line("travel", "10")
    result = summarize([d, c, b, a])
    assert list(result) == ["approved", "open", "rejected"]
    assert result == {
        "approved": (1, D("75.00")),
        "open": (2, D("50.00")),
        "rejected": (1, D("200.00")),
    }


def test_claims_do_not_share_lines():
    a = Claim("A", Role.EMPLOYEE)
    b = Claim("B", Role.EMPLOYEE)
    a.add_line("meals", "5")
    assert b.lines == []
