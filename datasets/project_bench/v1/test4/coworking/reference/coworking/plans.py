"""Membership plans, first-month proration and the meeting-room hours each plan includes."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Plan:
    """What a member pays each month and what the plan gives in return."""

    code: str
    name: str
    monthly_price: Decimal
    desk: str
    room_hours: int
    round_the_clock: bool


PLANS = {
    "flex": Plan("flex", "Flex", Decimal("150.00"), "hot", 2, round_the_clock=False),
    "resident": Plan("resident", "Resident", Decimal("320.00"), "fixed", 6, round_the_clock=True),
    "team": Plan("team", "Team", Decimal("1100.00"), "fixed", 20, round_the_clock=True),
}


def get_plan(code: str) -> Plan:
    """Return the plan with this code."""
    try:
        return PLANS[code]
    except KeyError:
        raise KeyError(f"unknown plan {code!r}") from None


def first_month_charge(plan: Plan, start: date) -> Decimal:
    """Charge for the month in which a membership starts.

    The member pays for the days from ``start`` to the end of that month, both
    included, at the monthly price divided by the days in the month. The result is
    rounded half up to cents.
    """
    days_in_month = calendar.monthrange(start.year, start.month)[1]
    days_used = days_in_month - start.day + 1
    charge = plan.monthly_price * days_used / days_in_month
    return charge.quantize(CENT, rounding=ROUND_HALF_UP)


class HourCredits:
    """Meeting-room hours included in each member's plan, renewed every calendar month.

    Hours are counted for the month of the most recent booking day seen.
    """

    def __init__(self) -> None:
        self._allowance: dict[str, int] = {}
        self._month: tuple[int, int] | None = None
        self._used: dict[str, int] = {}
        self._extra: dict[str, int] = {}

    def enrol(self, member_id: str, plan: Plan) -> None:
        """Give a member the monthly room hours of their plan."""
        self._allowance[member_id] = plan.room_hours

    def use(self, member_id: str, day: date, hours: int) -> int:
        """Take ``hours`` of room time on ``day`` from the member's allowance.

        Returns how many of those hours the allowance does not cover; they are
        invoiced separately.
        """
        if hours <= 0:
            raise ValueError("hours must be positive")
        covered = min(hours, self.remaining(member_id, day))
        self._used[member_id] = self._used.get(member_id, 0) + covered
        extra = hours - covered
        self._extra[member_id] = self._extra.get(member_id, 0) + extra
        return extra

    def remaining(self, member_id: str, day: date) -> int:
        """Included hours the member still has in the month of ``day``."""
        self._roll_over(day)
        return self._allowance.get(member_id, 0) - self._used.get(member_id, 0)

    def extra_hours(self, member_id: str) -> int:
        """Hours beyond the allowance in the current month, to be invoiced."""
        return self._extra.get(member_id, 0)

    def _roll_over(self, day: date) -> None:
        """Start every member's allowance afresh when ``day`` is in a new month."""
        month = (day.year, day.month)
        if month != self._month:
            self._month = month
            self._used.clear()
            self._extra.clear()
