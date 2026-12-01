"""Management reports over the claims register and the payout ledger."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from claims.intake import Claim, ClaimStatus
from claims.payouts import PayoutLedger
from claims.policies import Policy

AGE_BUCKETS = ((30, "0-30"), (60, "31-60"), (90, "61-90"))
SETTLED = (ClaimStatus.PAID, ClaimStatus.DECLINED, ClaimStatus.CLOSED)


def ageing_report(claims: list[Claim], today: date) -> dict[str, dict[str, int]]:
    """Count unsettled claims per line of business and age bucket.

    Age is the number of days since the claim was reported. Claims older than the
    last bucket are counted under "90+". Paid, declined and closed claims are left out.
    """
    report: dict[str, dict[str, int]] = {}
    for claim in claims:
        if claim.status not in SETTLED:
            age = (today - claim.reported_on).days
            if claim.line not in report:
                report[claim.line] = {label: 0 for _, label in AGE_BUCKETS}
                report[claim.line]["90+"] = 0
            placed = False
            for limit, label in AGE_BUCKETS:
                if not placed:
                    if age <= limit:
                        report[claim.line][label] += 1
                        placed = True
            if not placed:
                report[claim.line]["90+"] += 1
    return report


def status_counts(claims: list[Claim]) -> dict[str, int]:
    """Number of claims in each status, every status listed."""
    counts = {status.value: 0 for status in ClaimStatus}
    for claim in claims:
        counts[claim.status.value] += 1
    return counts


def loss_ratio(
    policies: list[Policy], claims: list[Claim], ledger: PayoutLedger
) -> dict[str, Decimal]:
    """Paid losses divided by written premium, per line, as a percentage.

    Lines with no premium are left out. Percentages are rounded half up to two places.
    """
    premium: dict[str, Decimal] = {}
    for policy in policies:
        premium[policy.line] = premium.get(policy.line, Decimal("0")) + policy.premium
    paid: dict[str, Decimal] = {}
    for claim in claims:
        paid[claim.line] = paid.get(claim.line, Decimal("0")) + ledger.paid_on_claim(
            claim.number
        )
    ratios = {}
    for line, written in sorted(premium.items()):
        if written > 0:
            ratio = paid.get(line, Decimal("0")) / written * 100
            ratios[line] = ratio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return ratios


def payment_rows(ledger: PayoutLedger, first: date, last: date) -> list[list[str]]:
    """Rows for the payments export: a header, then one row per payment in the period."""
    header = ["reference", "claim", "payee", "amount", "paid_on"]
    body = [
        [
            payment.reference,
            payment.claim_number,
            payment.payee,
            f"{payment.amount:.2f}",
            payment.paid_on.isoformat(),
        ]
        for payment in ledger.between(first, last)
    ]
    return [header, *body]
