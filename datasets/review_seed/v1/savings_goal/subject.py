"""Savings goal planner: projections, time to goal and required monthly deposits.

Deposits are made at the start of each month and interest is credited at
the end of the month on the whole balance, at annual_percent / 12, rounded
half up to cents every month.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
MILESTONES = (25, 50, 75, 100)


def months_between(start: date, end: date) -> int:
    """Return the number of whole months from start to end.

    A month counts only once its day-of-month is reached: 01-15 to 03-14 is
    1, 01-15 to 03-15 is 2. end before start raises ValueError.
    """
    if end < start:
        raise ValueError("end is before start")
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return months


def project_balance(current: Decimal, monthly_deposit: Decimal, annual_percent: Decimal, months: int) -> list[Decimal]:
    """Return the balance at the end of each of the next `months` months.

    Each month: add the deposit, then add to_cents(balance * annual/12/100).
    months=0 gives []. Negative months, deposit or rate raise ValueError.
    """
    if months < 0 or monthly_deposit < 0 or annual_percent < 0:
        raise ValueError("months, deposit and rate cannot be negative")
    rate = annual_percent / 100 / 12
    balance = current
    balances: list[Decimal] = []
    for _ in range(months):
        balance += monthly_deposit
        balance += (balance * rate).quantize(CENT, rounding=ROUND_HALF_UP)
        balances.append(balance)
    return balances


def months_to_reach(
    goal: Decimal,
    current: Decimal,
    monthly_deposit: Decimal,
    annual_percent: Decimal,
    max_months: int = 600,
) -> int | None:
    """Return how many months until the balance is >= goal.

    Returns 0 when current already reaches the goal and None when the goal
    is not reached within max_months (inclusive).
    """
    if current >= goal:
        return 0
    for month, balance in enumerate(project_balance(current, monthly_deposit, annual_percent, max_months), 1):
        if balance >= goal:
            return month
    return None


def _reaches(goal: Decimal, current: Decimal, deposit: Decimal, annual_percent: Decimal, months: int) -> bool:
    return project_balance(current, deposit, annual_percent, months)[-1] >= goal


def required_deposit(goal: Decimal, current: Decimal, months: int, annual_percent: Decimal) -> Decimal:
    """Return the smallest whole-cent monthly deposit that reaches goal in `months` months.

    Uses project_balance, so the monthly interest rounding is respected.
    Returns Decimal('0.00') when current already reaches the goal. months
    must be >= 1, otherwise ValueError.
    """
    if months < 1:
        raise ValueError("months must be at least 1")
    if current >= goal:
        return Decimal("0.00")
    rate = annual_percent / 100 / 12
    if rate == 0:
        estimate = (goal - current) / months
    else:
        growth = (1 + rate) ** months
        estimate = (goal - current * growth) / ((1 + rate) * (growth - 1) / rate)
    deposit = max(estimate, Decimal(0)).quantize(CENT, rounding=ROUND_CEILING)
    while deposit > 0 and _reaches(goal, current, deposit - CENT, annual_percent, months):
        deposit -= CENT
    while not _reaches(goal, current, deposit, annual_percent, months):
        deposit += CENT
    return deposit


class SavingsGoal:
    """A named target amount with a deadline and its deposits and withdrawals."""

    def __init__(self, name: str, target: Decimal, deadline: date) -> None:
        if target <= 0:
            raise ValueError("target must be positive")
        self.name = name.strip()
        self.target = target
        self.deadline = deadline
        self.movements: list[tuple[date, Decimal]] = []

    def balance(self) -> Decimal:
        """Return deposits minus withdrawals; Decimal('0') with no movements."""
        return sum((amount for _, amount in self.movements), Decimal("0"))

    def deposit(self, day: date, amount: Decimal) -> Decimal:
        """Record a deposit (amount > 0, else ValueError) and return the new balance."""
        if amount <= 0:
            raise ValueError("deposit must be positive")
        self.movements.append((day, amount))
        return self.balance()

    def withdraw(self, day: date, amount: Decimal) -> Decimal:
        """Record a withdrawal and return the new balance.

        amount must be > 0 and no more than the balance, otherwise ValueError.
        """
        if amount <= 0:
            raise ValueError("withdrawal must be positive")
        if amount > self.balance():
            raise ValueError("cannot withdraw more than the balance")
        self.movements.append((day, -amount))
        return self.balance()

    def progress_percent(self) -> int:
        """Return balance / target as a whole percent, rounded down and capped at 100."""
        percent = int(self.balance() * 100 / self.target)
        return min(percent, 100)

    def milestones_reached(self) -> list[int]:
        """Return the MILESTONES (ascending) that progress_percent() has reached or passed."""
        progress = self.progress_percent()
        return [m for m in MILESTONES if progress >= m]

    def on_track(self, today: date, monthly_deposit: Decimal) -> bool:
        """Return True if balance + monthly_deposit * whole months to the deadline >= target.

        Interest is ignored. If today is after the deadline only the current
        balance counts.
        """
        months = months_between(today, self.deadline) if today <= self.deadline else 0
        return self.balance() + monthly_deposit * months >= self.target
