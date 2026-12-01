"""Mortgage amortization schedule with optional extra monthly payments.

Rates are annual percentages compounded monthly. Every money figure is a
Decimal rounded half up to cents; interest is rounded each month, and the
final payment absorbs whatever rounding is left so the balance ends at 0.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def to_cents(value: Decimal) -> Decimal:
    """Round value half up to two decimal places."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def monthly_rate(annual_percent: Decimal) -> Decimal:
    """Return the monthly rate as a fraction: annual_percent / 100 / 12 (unrounded).

    Raises ValueError for a negative rate.
    """
    if annual_percent < 0:
        raise ValueError("rate cannot be negative")
    return annual_percent / 100 / 12


def monthly_payment(principal: Decimal, annual_percent: Decimal, years: int) -> Decimal:
    """Return the level monthly payment, rounded half up to cents.

    Uses P * r / (1 - (1 + r) ** -n) with n = years * 12, or P / n when the
    rate is zero. principal must be > 0 and years >= 1, otherwise ValueError.
    """
    if principal <= 0:
        raise ValueError("principal must be positive")
    if years < 1:
        raise ValueError("term must be at least one year")
    rate = monthly_rate(annual_percent)
    months = years * 12
    if rate == 0:
        return to_cents(principal / months)
    factor = (1 + rate) ** months
    return to_cents(principal * rate * factor / (factor - 1))


@dataclass(frozen=True)
class Row:
    month: int
    payment: Decimal
    interest: Decimal
    principal: Decimal
    balance: Decimal


def schedule(
    principal: Decimal, annual_percent: Decimal, years: int, extra: Decimal = Decimal("0")
) -> list[Row]:
    """Return one Row per month until the loan is repaid.

    Each month the interest is to_cents(balance * monthly rate); the payment
    is the level payment plus `extra`, of which everything above the
    interest repays principal. When that would repay the whole balance, or
    in the last month of the term, the row repays exactly the remaining
    balance. extra must be >= 0, otherwise ValueError.
    """
    if extra < 0:
        raise ValueError("extra payment cannot be negative")
    payment = monthly_payment(principal, annual_percent, years)
    rate = monthly_rate(annual_percent)
    last_month = years * 12
    balance = to_cents(principal)
    rows: list[Row] = []
    month = 0
    while balance > 0:
        month += 1
        interest = to_cents(balance * rate)
        repaid = payment + extra - interest
        if repaid >= balance or month == last_month:
            repaid = balance
        balance -= repaid
        rows.append(Row(month, interest + repaid, interest, repaid, balance))
    return rows


def total_interest(rows: list[Row]) -> Decimal:
    """Return the interest summed over all rows; Decimal('0') for no rows."""
    return sum((row.interest for row in rows), Decimal("0"))


def balance_after(rows: list[Row], month: int) -> Decimal:
    """Return the balance left after the given month (1-based).

    Raises IndexError when month is below 1 or past the last row.
    """
    if month < 1 or month > len(rows):
        raise IndexError(month)
    return rows[month - 1].balance


def interest_saved(principal: Decimal, annual_percent: Decimal, years: int, extra: Decimal) -> Decimal:
    """Return total interest without extra payments minus total interest with them."""
    plain = total_interest(schedule(principal, annual_percent, years))
    faster = total_interest(schedule(principal, annual_percent, years, extra))
    return plain - faster


def yearly_summary(rows: list[Row]) -> list[tuple[int, Decimal, Decimal]]:
    """Return (year, interest paid, principal repaid) per loan year, in year order.

    Year 1 is months 1-12, year 2 is months 13-24 and so on. A last,
    partial year is included. No rows gives [].
    """
    summary: list[tuple[int, Decimal, Decimal]] = []
    for row in rows:
        year = (row.month - 1) // 12 + 1
        if summary and summary[-1][0] == year:
            _, interest, repaid = summary[-1]
            summary[-1] = (year, interest + row.interest, repaid + row.principal)
        else:
            summary.append((year, row.interest, row.principal))
    return summary
