"""Late fee policy with a grace period, monthly interest, a cap and first-time waivers.

No fee is charged while the payment is within the grace period. After it,
the fee is a flat amount plus monthly_percent of the amount due for every
started 30-day period since the due date, capped at cap_percent of the
amount due. Fees are rounded half up to cents once, at the end.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


@dataclass(frozen=True)
class LateFeePolicy:
    grace_days: int = 5
    flat_fee: Decimal = Decimal("25.00")
    monthly_percent: Decimal = Decimal("1.5")
    cap_percent: Decimal = Decimal("10")
    min_balance: Decimal = Decimal("10.00")

    def __post_init__(self) -> None:
        if self.grace_days < 0:
            raise ValueError("grace_days cannot be negative")
        if self.flat_fee < 0 or self.monthly_percent < 0 or self.cap_percent < 0:
            raise ValueError("fees and percentages cannot be negative")


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    customer: str
    amount: Decimal
    due: date


def days_late(due: date, today: date) -> int:
    """Return the days from due to today, or 0 when today is on or before due."""
    return max(0, (today - due).days)


def is_within_grace(due: date, today: date, policy: LateFeePolicy) -> bool:
    """Return True when days_late is at most policy.grace_days (the last grace day is included)."""
    return days_late(due, today) <= policy.grace_days


def started_months(days: int) -> int:
    """Return the number of started 30-day periods: 0 -> 0, 1..30 -> 1, 31..60 -> 2.

    Negative days raise ValueError.
    """
    if days < 0:
        raise ValueError("days cannot be negative")
    return -(-days // 30)


def late_fee(amount: Decimal, due: date, today: date, policy: LateFeePolicy) -> Decimal:
    """Return the late fee on an amount due, rounded half up to cents.

    Returns 0.00 within the grace period or when amount is below
    policy.min_balance (a balance equal to it is charged). Otherwise the
    fee is min(flat + amount * monthly% * started_months, amount * cap%).
    amount must be > 0, otherwise ValueError.
    """
    if amount <= 0:
        raise ValueError("amount must be positive")
    if amount < policy.min_balance or is_within_grace(due, today, policy):
        return Decimal("0.00")
    months = started_months(days_late(due, today))
    fee = policy.flat_fee + amount * policy.monthly_percent / 100 * months
    cap = amount * policy.cap_percent / 100
    return min(fee, cap).quantize(CENT, rounding=ROUND_HALF_UP)


def assess(
    invoices: list[Invoice],
    today: date,
    policy: LateFeePolicy,
    first_time: set[str] | None = None,
) -> list[tuple[str, Decimal]]:
    """Return (invoice id, fee) for every invoice with a fee above 0.

    For each customer named in first_time (compared ignoring case and
    spaces) the fee on their charged invoice with the earliest due date is
    waived; on equal due dates the smallest invoice id is waived. Waived and
    zero fees are left out. Sorted by fee, highest first, then by id.
    """
    waivers = {name.strip().casefold() for name in (first_time or set())}
    fees = {inv.invoice_id: late_fee(inv.amount, inv.due, today, policy) for inv in invoices}
    waived: set[str] = set()
    for customer in waivers:
        charged = [
            inv for inv in invoices
            if inv.customer.strip().casefold() == customer and fees[inv.invoice_id] > 0
        ]
        if charged:
            first = min(charged, key=lambda inv: (inv.due, inv.invoice_id))
            waived.add(first.invoice_id)
    result = [(iid, fee) for iid, fee in fees.items() if fee > 0 and iid not in waived]
    return sorted(result, key=lambda item: (-item[1], item[0]))


def total_fees(assessment: list[tuple[str, Decimal]]) -> Decimal:
    """Return the sum of the fees in an assessment; Decimal('0.00') when empty."""
    total = Decimal("0.00")
    for _, fee in assessment:
        total += fee
    return total


def fee_schedule(amount: Decimal, due: date, checkpoints: list[date], policy: LateFeePolicy) -> list[Decimal]:
    """Return late_fee for each checkpoint date, in the order given."""
    return [late_fee(amount, due, day, policy) for day in checkpoints]
