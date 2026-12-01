"""Progressive income tax with brackets, a tapered personal allowance and gross-up.

A bracket (lower, rate) taxes the income above `lower` up to the next
bracket's lower bound at `rate` percent. Income exactly equal to a bound is
still in the lower bracket. Tax per bracket is rounded half up to cents.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ALLOWANCE = Decimal("12570")
TAPER_START = Decimal("100000")


def to_cents(value: Decimal) -> Decimal:
    """Round value half up to two decimal places."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class TaxSchedule:
    """An ordered list of (lower bound, rate percent) brackets."""

    def __init__(self, brackets: list[tuple[int | Decimal, int | Decimal]]) -> None:
        """Validate and store the brackets.

        The first lower bound must be 0, bounds must strictly increase and
        every rate must be within 0..100 inclusive, otherwise ValueError.
        """
        if not brackets or Decimal(brackets[0][0]) != 0:
            raise ValueError("the first bracket must start at 0")
        cleaned: list[tuple[Decimal, Decimal]] = []
        for lower, rate in brackets:
            lower_d, rate_d = Decimal(lower), Decimal(rate)
            if cleaned and lower_d <= cleaned[-1][0]:
                raise ValueError("bracket bounds must increase")
            if rate_d < 0 or rate_d > 100:
                raise ValueError("rates must be between 0 and 100")
            cleaned.append((lower_d, rate_d))
        self.brackets = cleaned

    def breakdown(self, income: Decimal) -> list[tuple[Decimal, Decimal | None, Decimal, Decimal]]:
        """Return (lower, upper, amount taxed, tax) for each bracket the income reaches.

        upper is None for the top bracket. Brackets the income does not go
        above are left out, so income 0 gives []. Negative income raises ValueError.
        """
        if income < 0:
            raise ValueError("income cannot be negative")
        rows = []
        for index, (lower, rate) in enumerate(self.brackets):
            if income <= lower:
                break
            upper = self.brackets[index + 1][0] if index + 1 < len(self.brackets) else None
            top = income if upper is None else min(income, upper)
            amount = top - lower
            rows.append((lower, upper, amount, to_cents(amount * rate / 100)))
        return rows

    def tax(self, income: Decimal) -> Decimal:
        """Return the total tax: the sum of the rounded per-bracket taxes."""
        return sum((row[3] for row in self.breakdown(income)), Decimal("0.00"))

    def marginal_rate(self, income: Decimal) -> Decimal:
        """Return the rate that applies to the next unit above income.

        That is the rate of the last bracket whose lower bound is strictly
        below income, or the first bracket's rate when income is 0.
        """
        rate = self.brackets[0][1]
        for lower, bracket_rate in self.brackets:
            if lower < income:
                rate = bracket_rate
        return rate

    def effective_rate(self, income: Decimal) -> Decimal:
        """Return tax / income * 100 rounded half up to 2 places; 0 for income 0."""
        if income == 0:
            return Decimal("0")
        return (self.tax(income) / income * 100).quantize(CENT, rounding=ROUND_HALF_UP)

    def gross_for_net(self, net: Decimal) -> int:
        """Return the smallest whole-unit gross income whose income minus tax is >= net.

        net must be >= 0 and the top rate must be below 100, otherwise ValueError.
        """
        if net < 0:
            raise ValueError("net cannot be negative")
        if self.brackets[-1][1] >= 100:
            raise ValueError("top rate of 100% cannot be grossed up")
        low, high = 0, 1
        while high - self.tax(Decimal(high)) < net:
            high *= 2
        while low < high:
            middle = (low + high) // 2
            if middle - self.tax(Decimal(middle)) >= net:
                high = middle
            else:
                low = middle + 1
        return low


def personal_allowance(income: Decimal) -> Decimal:
    """Return the tax-free allowance for an income.

    The full ALLOWANCE applies up to TAPER_START inclusive; above it the
    allowance drops by 1 for every whole 2 of income over TAPER_START and
    never goes below 0. Negative income raises ValueError.
    """
    if income < 0:
        raise ValueError("income cannot be negative")
    if income <= TAPER_START:
        return ALLOWANCE
    reduction = (income - TAPER_START) // 2
    return max(ALLOWANCE - reduction, Decimal("0"))


def taxable_income(gross: Decimal, deductions: list[Decimal] | None = None) -> Decimal:
    """Return gross minus the personal allowance minus deductions, never below 0.

    A negative deduction raises ValueError.
    """
    items = [] if deductions is None else deductions
    if any(item < 0 for item in items):
        raise ValueError("deductions cannot be negative")
    remaining = gross - personal_allowance(gross) - sum(items, Decimal("0"))
    return max(remaining, Decimal("0"))
