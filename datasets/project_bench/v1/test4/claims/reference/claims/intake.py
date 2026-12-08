"""Claim intake: first notice of loss, claim numbers and the register of claims."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from claims import assessment
from claims.policies import PolicyBook

REPORTING_WINDOW_DAYS = {"home": 30, "motor": 14, "travel": 60}


class ClaimStatus(str, Enum):
    """Where a claim is in its life."""

    OPEN = "open"
    APPROVED = "approved"
    DECLINED = "declined"
    PAID = "paid"
    CLOSED = "closed"


@dataclass(frozen=True)
class Loss:
    """What the claimant tells us at first notice: when, how much and what happened."""

    day: date
    claimed: Decimal
    description: str


@dataclass
class Claim:
    """One claim made under a policy."""

    number: str
    policy_number: str
    line: str
    loss_date: date
    reported_on: date
    claimed: Decimal
    description: str
    notes: list[str]
    status: ClaimStatus = ClaimStatus.OPEN
    fast_track: bool = False
    approved_amount: Decimal | None = None


def reporting_deadline(line: str, loss_date: date) -> date:
    """Return the last day on which a loss of this line may be reported.

    The window counts calendar days after the loss: a motor loss on 1 March has a
    14-day window, so it may be reported up to and including 15 March.
    """
    window = REPORTING_WINDOW_DAYS[line]
    return loss_date + timedelta(days=window)


class ClaimIntake:
    """Opens claims against the policy book and keeps the register of claims."""

    def __init__(self, book: PolicyBook, prefix: str = "CL") -> None:
        self._book = book
        self._prefix = prefix
        self._sequence = 0
        self._claims: dict[str, Claim] = {}

    def report(
        self,
        policy_number: str,
        loss: Loss,
        reported_on: date,
        notes: list[str] | None = None,
    ) -> Claim:
        """Open a claim for a loss and return it.

        The policy must be in force on the day of the loss and the loss must be
        reported by the deadline of the policy's line. ``notes`` are the handler's
        first notes on this claim.
        """
        policy = self._book.get(policy_number)
        if not self._book.in_force(policy_number, loss.day):
            raise ValueError(f"policy {policy_number} was not in force on {loss.day}")
        if reported_on < loss.day:
            raise ValueError("a loss cannot be reported before it happened")
        if reported_on > reporting_deadline(policy.line, loss.day):
            raise ValueError("loss reported after the reporting deadline")
        if loss.claimed <= 0:
            raise ValueError("claimed amount must be positive")
        claim = Claim(
            number=self._next_number(reported_on),
            policy_number=policy_number,
            line=policy.line,
            loss_date=loss.day,
            reported_on=reported_on,
            claimed=loss.claimed,
            description=loss.description.strip(),
            notes=list(notes or []),
        )
        claim.fast_track = assessment.is_fast_track(claim)
        self._claims[claim.number] = claim
        return claim

    def _next_number(self, day: date) -> str:
        self._sequence += 1
        return f"{self._prefix}-{day.year}-{self._sequence:05d}"

    def get(self, number: str) -> Claim:
        """Return the claim with this number."""
        try:
            return self._claims[number]
        except KeyError:
            raise KeyError(f"unknown claim {number}") from None

    def add_note(self, number: str, text: str) -> None:
        """Append a handler's note to one claim."""
        text = text.strip()
        if not text:
            raise ValueError("empty note")
        self.get(number).notes.append(text)

    def all_claims(self) -> list[Claim]:
        """Every claim in the register, oldest first."""
        return list(self._claims.values())

    def for_policy(self, policy_number: str) -> list[Claim]:
        """Claims made under one policy, oldest first."""
        return [c for c in self._claims.values() if c.policy_number == policy_number]

    def withdraw_unassessed(self, reported_before: date) -> list[str]:
        """Drop open claims reported before ``reported_before`` and return their numbers.

        Claims that have been assessed, paid or closed stay in the register.
        """
        withdrawn = []
        for number, claim in list(self._claims.items()):
            if claim.status is ClaimStatus.OPEN and claim.reported_on < reported_before:
                del self._claims[number]
                withdrawn.append(number)
        return withdrawn
