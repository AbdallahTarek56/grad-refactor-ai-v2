"""Insurance policies and the book that holds them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

LINES = ("home", "motor", "travel")


@dataclass(frozen=True)
class Policy:
    """A policy covering one holder for a period of time.

    Cover runs from ``start`` to ``end``, both days included. ``limit`` is the most the
    insurer pays for one claim and ``deductible`` the part of every loss the holder
    carries himself.
    """

    number: str
    holder: str
    line: str
    start: date
    end: date
    limit: Decimal
    deductible: Decimal
    premium: Decimal

    def covers(self, day: date) -> bool:
        """Return True when ``day`` falls inside the cover period."""
        return self.start <= day <= self.end


class PolicyBook:
    """All policies the office administers, keyed by policy number."""

    def __init__(self) -> None:
        self._policies: dict[str, Policy] = {}
        self._cancelled: dict[str, date] = {}

    def add(self, policy: Policy) -> None:
        """Register a new policy after checking that its terms make sense."""
        if policy.number in self._policies:
            raise ValueError(f"policy {policy.number} already exists")
        if policy.line not in LINES:
            raise ValueError(f"unknown line of business {policy.line!r}")
        if policy.end < policy.start:
            raise ValueError("a policy cannot end before it starts")
        if policy.limit <= 0 or policy.deductible < 0:
            raise ValueError("limit must be positive and deductible not negative")
        self._policies[policy.number] = policy

    def get(self, number: str) -> Policy:
        """Return the policy with this number."""
        try:
            return self._policies[number]
        except KeyError:
            raise KeyError(f"unknown policy {number}") from None

    def cancel(self, number: str, effective: date) -> None:
        """Cancel a policy; it gives no cover from ``effective`` onwards."""
        policy = self.get(number)
        if effective < policy.start:
            raise ValueError("cannot cancel before the policy starts")
        self._cancelled[number] = effective

    def in_force(self, number: str, day: date) -> bool:
        """Return True when the policy covers ``day`` and was not cancelled by then."""
        policy = self.get(number)
        cancelled = self._cancelled.get(number)
        if cancelled is not None and day >= cancelled:
            return False
        return policy.covers(day)

    def by_holder(self, holder: str) -> list[Policy]:
        """Policies of one holder, oldest first."""
        owned = [p for p in self._policies.values() if p.holder == holder]
        return sorted(owned, key=lambda p: p.start)

    def all(self) -> list[Policy]:
        """Every policy in the book, in policy-number order."""
        return [self._policies[n] for n in sorted(self._policies)]
