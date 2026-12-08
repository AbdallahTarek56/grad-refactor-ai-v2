"""Assessment rules: fast track, investigation referral, exclusions and the payable amount."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from claims import intake
from claims.policies import Policy

FAST_TRACK_LIMIT = {"home": Decimal("2500"), "motor": Decimal("1500"), "travel": Decimal("800")}
FAST_TRACK_REPORTED_WITHIN_DAYS = 7
EXCLUDED_CAUSES = ("wear and tear", "gradual deterioration", "wilful damage", "racing")
NEW_POLICY_DAYS = 60
FREQUENT_CLAIMS = 3


@dataclass(frozen=True)
class Decision:
    """The outcome of assessing one claim."""

    claim_number: str
    approved: bool
    amount: Decimal
    reason: str


def is_fast_track(claim: intake.Claim) -> bool:
    """Small claims reported within a week of the loss skip the desk review."""
    limit = FAST_TRACK_LIMIT.get(claim.line, Decimal("0"))
    delay = (claim.reported_on - claim.loss_date).days
    return claim.claimed <= limit and delay <= FAST_TRACK_REPORTED_WITHIN_DAYS


def needs_investigation(
    claim: intake.Claim, policy: Policy, history: list[intake.Claim]
) -> bool:
    """Refer a claim to the investigation team.

    A claim is referred when the loss happened within the first 60 days of the
    policy, or when the holder already made three or more claims under this policy
    in the year before the loss.
    """
    if claim.loss_date < policy.start + timedelta(days=NEW_POLICY_DAYS):
        return True
    year_before = claim.loss_date - timedelta(days=365)
    earlier = [
        c
        for c in history
        if c.number != claim.number and year_before <= c.loss_date < claim.loss_date
    ]
    return len(earlier) >= FREQUENT_CLAIMS


def excluded_cause(description: str) -> str | None:
    """Return the excluded cause named in a loss description, if there is one."""
    text = description.lower()
    for cause in EXCLUDED_CAUSES:
        if cause in text:
            return cause
    return None


def payable_amount(loss: Decimal, policy: Policy) -> Decimal:
    """Return what the insurer pays for a covered loss.

    The holder's deductible is taken off the loss first; what remains is paid up to
    the policy limit. The result is never negative.
    """
    payable = min(loss - policy.deductible, policy.limit)
    return max(payable, Decimal("0"))


def assess(
    claim: intake.Claim, policy: Policy, assessed_loss: Decimal | None = None
) -> Decision:
    """Decide an open claim and update its status.

    ``assessed_loss`` is the loss adjuster's figure; without one the claimed amount
    is used.
    """
    if claim.status is not intake.ClaimStatus.OPEN:
        raise ValueError(f"claim {claim.number} is not open")
    cause = excluded_cause(claim.description)
    if cause is not None:
        claim.status = intake.ClaimStatus.DECLINED
        return Decision(claim.number, False, Decimal("0"), f"excluded cause: {cause}")
    loss = claim.claimed if assessed_loss is None else assessed_loss
    amount = payable_amount(loss, policy)
    if amount == 0:
        claim.status = intake.ClaimStatus.DECLINED
        return Decision(claim.number, False, amount, "loss within the deductible")
    claim.status = intake.ClaimStatus.APPROVED
    claim.approved_amount = amount
    return Decision(claim.number, True, amount, "approved")
