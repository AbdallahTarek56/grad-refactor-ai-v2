"""Dividend reinvestment plan (DRIP) with withholding tax and leftover cash.

Each dividend is paid on the shares held, tax is withheld, and the net cash
is added to the account's cash. When the cash reaches the minimum reinvest
amount it buys as many shares as it can: fractional shares are truncated
to 4 decimal places, whole-share plans buy only whole shares.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
SHARE_STEP = Decimal("0.0001")


def to_cents(value: Decimal) -> Decimal:
    """Round value half up to two decimal places."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def net_dividend(shares: Decimal, per_share: Decimal, withholding_percent: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """Return (gross, tax, net) for a dividend.

    gross = to_cents(shares * per_share); tax = to_cents(gross * withholding
    / 100); net = gross - tax. withholding_percent must be within 0..100
    inclusive, otherwise ValueError.
    """
    if withholding_percent < 0 or withholding_percent > 100:
        raise ValueError("withholding must be between 0 and 100")
    gross = to_cents(shares * per_share)
    tax = to_cents(gross * withholding_percent / 100)
    return gross, tax, gross - tax


def shares_purchasable(cash: Decimal, price: Decimal, fractional: bool = True) -> Decimal:
    """Return the shares cash can buy at price, rounded down.

    Fractional plans truncate to 4 decimal places, whole-share plans to an
    integer (returned as Decimal). price must be > 0 and cash >= 0,
    otherwise ValueError.
    """
    if price <= 0:
        raise ValueError("price must be positive")
    if cash < 0:
        raise ValueError("cash cannot be negative")
    step = SHARE_STEP if fractional else Decimal("1")
    return (cash / price).quantize(step, rounding=ROUND_DOWN)


@dataclass
class DividendRecord:
    pay_date: date
    gross: Decimal
    tax: Decimal
    shares_bought: Decimal
    cash_after: Decimal


@dataclass
class DripAccount:
    shares: Decimal
    withholding_percent: Decimal = Decimal("0")
    fractional: bool = True
    min_reinvest: Decimal = Decimal("10")
    cash: Decimal = Decimal("0.00")
    history: list[DividendRecord] = field(default_factory=list)

    def receive_dividend(self, pay_date: date, per_share: Decimal, price: Decimal) -> DividendRecord:
        """Pay a dividend on the current shares, reinvest if possible, and record it.

        pay_date must be strictly after the previous record's date
        (ValueError otherwise). Net cash is added to self.cash; when the
        cash is >= min_reinvest (inclusive) shares_purchasable() shares are
        bought and their cost, rounded half up to cents, leaves the cash.
        """
        if self.history and pay_date <= self.history[-1].pay_date:
            raise ValueError("dividends must be recorded in date order")
        gross, tax, net = net_dividend(self.shares, per_share, self.withholding_percent)
        self.cash += net
        bought = Decimal("0")
        if self.cash >= self.min_reinvest:
            bought = shares_purchasable(self.cash, price, self.fractional)
            self.cash -= to_cents(bought * price)
            self.shares += bought
        record = DividendRecord(pay_date, gross, tax, bought, self.cash)
        self.history.append(record)
        return record

    def total_gross(self) -> Decimal:
        """Return the gross dividends received so far; Decimal('0') with no history."""
        return sum((r.gross for r in self.history), Decimal("0"))

    def total_tax(self) -> Decimal:
        """Return the tax withheld so far; Decimal('0') with no history."""
        return sum((r.tax for r in self.history), Decimal("0"))

    def shares_from_dividends(self) -> Decimal:
        """Return the shares bought by reinvestment so far."""
        return sum((r.shares_bought for r in self.history), Decimal("0"))

    def value(self, price: Decimal) -> Decimal:
        """Return shares * price + cash rounded half up to cents."""
        return to_cents(self.shares * price + self.cash)


def project_drip(
    shares: Decimal, per_share: Decimal, price: Decimal, periods: int, withholding_percent: Decimal = Decimal("0")
) -> Decimal:
    """Return the shares held after `periods` equal dividends, all reinvested fractionally.

    Uses a fractional DripAccount with no minimum. periods must be >= 0,
    otherwise ValueError; 0 periods returns shares unchanged.
    """
    if periods < 0:
        raise ValueError("periods cannot be negative")
    account = DripAccount(shares, withholding_percent, True, Decimal("0"))
    for number in range(periods):
        account.receive_dividend(date.fromordinal(1 + number), per_share, price)
    return account.shares
