"""Payouts on approved claims, in one payment or in instalments."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from claims.intake import Claim, ClaimStatus


@dataclass(frozen=True)
class Payment:
    """Money sent to a payee on a claim."""

    claim_number: str
    payee: str
    amount: Decimal
    paid_on: date
    reference: str


class PayoutLedger:
    """Every payment the office has made, in the order they were made."""

    def __init__(self) -> None:
        self._payments: list[Payment] = []

    def pay(
        self, claim: Claim, payee: str, paid_on: date, amount: Decimal | None = None
    ) -> Payment:
        """Pay an approved claim, in full or as one instalment.

        Without ``amount`` the whole outstanding balance is paid. The total paid on a
        claim never exceeds its approved amount, and the claim is marked paid once
        the total reaches it.
        """
        if claim.status is not ClaimStatus.APPROVED or claim.approved_amount is None:
            raise ValueError(f"claim {claim.number} is not approved for payment")
        outstanding = claim.approved_amount - self.paid_on_claim(claim.number)
        amount = outstanding if amount is None else amount
        if amount <= 0 or amount > outstanding:
            raise ValueError(f"payment must be between 0 and {outstanding}")
        sequence = len(self.for_claim(claim.number)) + 1
        payment = Payment(
            claim_number=claim.number,
            payee=payee,
            amount=amount,
            paid_on=paid_on,
            reference=f"{claim.number}/{sequence}",
        )
        self._payments.append(payment)
        if amount == outstanding:
            claim.status = ClaimStatus.PAID
        return payment

    def for_claim(self, claim_number: str) -> list[Payment]:
        """Payments made on one claim, first to last."""
        return [p for p in self._payments if p.claim_number == claim_number]

    def paid_on_claim(self, claim_number: str) -> Decimal:
        """Total paid so far on one claim."""
        return sum((p.amount for p in self.for_claim(claim_number)), Decimal("0"))

    def between(self, first: date, last: date) -> list[Payment]:
        """Payments made from ``first`` to ``last``, both days included."""
        return [p for p in self._payments if first <= p.paid_on <= last]

    def total(self) -> Decimal:
        """Everything paid out so far."""
        return sum((p.amount for p in self._payments), Decimal("0"))
