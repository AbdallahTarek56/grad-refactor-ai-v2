"""Expense claims: per-category caps, receipt rules and approval limits by role.

Amounts are Decimal rounded to cents. A claim can be approved only by
someone else whose role is strictly higher than the claimant's and whose
approval limit covers the claim's reimbursable total.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import IntEnum


class Role(IntEnum):
    EMPLOYEE = 0
    MANAGER = 1
    DIRECTOR = 2
    CFO = 3


# Inclusive approval limits; None means no limit.
APPROVAL_LIMITS: dict[Role, Decimal | None] = {
    Role.EMPLOYEE: Decimal("0"),
    Role.MANAGER: Decimal("1000"),
    Role.DIRECTOR: Decimal("10000"),
    Role.CFO: None,
}
# Highest reimbursable amount per line; None means no cap.
CATEGORY_CAPS: dict[str, Decimal | None] = {
    "meals": Decimal("75"),
    "lodging": Decimal("250"),
    "supplies": Decimal("200"),
    "travel": None,
}
RECEIPT_THRESHOLD = Decimal("25")


def cents(value: Decimal | str | int) -> Decimal:
    """Return value as Decimal rounded half up to two decimal places."""
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def parse_role(text: str) -> Role:
    """Return the Role named by text, ignoring case and surrounding spaces.

    Raises ValueError for an unknown name.
    """
    try:
        return Role[text.strip().upper()]
    except KeyError:
        raise ValueError(f"unknown role {text!r}") from None


def reimbursable(category: str, amount: Decimal) -> Decimal:
    """Return the part of amount that can be paid back: min(amount, category cap).

    The category is case-insensitive; an unknown one raises KeyError.
    amount must be > 0, otherwise ValueError.
    """
    cap = CATEGORY_CAPS[category.strip().lower()]
    if amount <= 0:
        raise ValueError("amount must be positive")
    if cap is None:
        return cents(amount)
    return cents(min(amount, cap))


def can_approve(role: Role, total: Decimal) -> bool:
    """Return True when role's approval limit is >= total (limits are inclusive)."""
    limit = APPROVAL_LIMITS[role]
    return limit is None or total <= limit


def required_role(total: Decimal) -> Role:
    """Return the lowest role above EMPLOYEE that may approve total."""
    for role in sorted(Role):
        if role > Role.EMPLOYEE and can_approve(role, total):
            return role
    return Role.CFO


@dataclass
class ExpenseLine:
    category: str
    amount: Decimal
    has_receipt: bool


class Claim:
    """One person's expense claim, open until approved or rejected."""

    def __init__(self, claimant: str, claimant_role: Role) -> None:
        self.claimant = claimant.strip()
        self.claimant_role = claimant_role
        self.lines: list[ExpenseLine] = []
        self.status = "open"
        self.decided_by: str | None = None
        self.note = ""

    def _require_open(self) -> None:
        if self.status != "open":
            raise RuntimeError(f"claim is already {self.status}")

    def add_line(self, category: str, amount: Decimal | str, has_receipt: bool = True) -> Decimal:
        """Add an expense and return its reimbursable amount.

        Lines strictly above RECEIPT_THRESHOLD need a receipt (ValueError
        otherwise); a line of exactly the threshold does not. Category and
        amount are checked as in reimbursable(). Raises RuntimeError once the
        claim is decided.
        """
        self._require_open()
        value = cents(amount)
        key = category.strip().lower()
        paid = reimbursable(key, value)
        if value > RECEIPT_THRESHOLD and not has_receipt:
            raise ValueError("receipt required")
        self.lines.append(ExpenseLine(key, value, has_receipt))
        return paid

    def total_claimed(self) -> Decimal:
        """Return the sum of the amounts as entered; Decimal('0.00') when empty."""
        return sum((line.amount for line in self.lines), Decimal("0.00"))

    def total_reimbursable(self) -> Decimal:
        """Return the sum of the capped amounts; Decimal('0.00') when empty."""
        total = Decimal("0.00")
        for line in self.lines:
            total += reimbursable(line.category, line.amount)
        return total

    def approve(self, approver: str, approver_role: Role) -> Decimal:
        """Approve the claim and return the amount to pay.

        Raises PermissionError when the approver is the claimant (names
        compared ignoring case and spaces), when approver_role is not strictly
        higher than the claimant's role, or when the role's limit is below the
        reimbursable total. Raises ValueError for a claim with no lines and
        RuntimeError when already decided.
        """
        self._require_open()
        if not self.lines:
            raise ValueError("nothing to approve")
        if approver.strip().casefold() == self.claimant.casefold():
            raise PermissionError("cannot approve your own claim")
        if approver_role <= self.claimant_role:
            raise PermissionError("approver must outrank the claimant")
        total = self.total_reimbursable()
        if not can_approve(approver_role, total):
            raise PermissionError("amount above approval limit")
        self.status = "approved"
        self.decided_by = approver.strip()
        return total

    def reject(self, approver: str, reason: str) -> None:
        """Reject the claim with a reason (stripped; blank raises ValueError).

        Raises RuntimeError when already decided.
        """
        self._require_open()
        if not reason.strip():
            raise ValueError("a reason is required")
        self.status = "rejected"
        self.decided_by = approver.strip()
        self.note = reason.strip()


def summarize(claims: list[Claim]) -> dict[str, tuple[int, Decimal]]:
    """Return {status: (number of claims, summed reimbursable total)}.

    Only statuses that occur are included; keys are sorted alphabetically.
    An empty list gives {}.
    """
    summary: dict[str, tuple[int, Decimal]] = {}
    for claim in claims:
        count, total = summary.get(claim.status, (0, Decimal("0.00")))
        summary[claim.status] = (count + 1, total + claim.total_reimbursable())
    return dict(sorted(summary.items()))
