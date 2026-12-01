"""Credit limit checks with pending authorization holds.

An authorization places a hold that reduces the available credit until it
is captured (posted to the balance), released, or expires. Amounts are
integer cents and times are datetimes passed in by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

HOLD_LIFETIME = timedelta(days=7)


class CreditDeclined(Exception):
    """Raised when an authorization does not fit in the available credit."""


@dataclass(frozen=True)
class Hold:
    hold_id: str
    amount: int
    created: datetime

    def expires(self) -> datetime:
        """Return the moment the hold stops counting: created + HOLD_LIFETIME."""
        return self.created + HOLD_LIFETIME

    def is_active(self, now: datetime) -> bool:
        """Return True while now is strictly before expires()."""
        return now < self.expires()


def hold_number(hold_id: str) -> int:
    """Return the number in a hold id such as 'H12' (-> 12); anything else raises ValueError."""
    if not hold_id.startswith("H") or not hold_id[1:].isdigit():
        raise ValueError(f"bad hold id {hold_id!r}")
    return int(hold_id[1:])


class CreditAccount:
    """A credit line with a posted balance and pending holds."""

    def __init__(self, account_id: str, limit: int, buffer_percent: int = 0) -> None:
        if limit < 0 or buffer_percent < 0:
            raise ValueError("limit and buffer cannot be negative")
        self.account_id = account_id
        self.limit = limit
        self.buffer_percent = buffer_percent
        self.balance = 0
        self.holds: dict[str, Hold] = {}
        self._issued = 0

    def held_amount(self, now: datetime) -> int:
        """Return the total of the holds still active at now."""
        return sum(h.amount for h in self.holds.values() if h.is_active(now))

    def available(self, now: datetime) -> int:
        """Return limit - balance - active holds; it can be negative."""
        return self.limit - self.balance - self.held_amount(now)

    def authorize(self, amount: int, now: datetime) -> str:
        """Place a hold and return its id ('H1', 'H2', ... in issue order).

        The amount may use the available credit plus buffer_percent of the
        limit (rounded down to a cent); exactly that much is accepted.
        Anything more raises CreditDeclined and issues no id. amount must be
        > 0, otherwise ValueError.
        """
        if amount <= 0:
            raise ValueError("amount must be positive")
        headroom = self.available(now) + self.limit * self.buffer_percent // 100
        if amount > headroom:
            raise CreditDeclined(f"{amount} exceeds headroom {headroom}")
        self._issued += 1
        hold_id = f"H{self._issued}"
        self.holds[hold_id] = Hold(hold_id, amount, now)
        return hold_id

    def _active_hold(self, hold_id: str, now: datetime) -> Hold:
        hold = self.holds[hold_id]
        if not hold.is_active(now):
            raise KeyError(hold_id)
        return hold

    def capture(self, hold_id: str, amount: int, now: datetime) -> int:
        """Post amount from an active hold to the balance and return the new balance.

        The hold is removed. Unknown or expired holds raise KeyError; amount
        must be within 1..hold amount inclusive, otherwise ValueError.
        """
        hold = self._active_hold(hold_id, now)
        if amount < 1 or amount > hold.amount:
            raise ValueError("capture must be between 1 and the held amount")
        del self.holds[hold_id]
        self.balance += amount
        return self.balance

    def release(self, hold_id: str) -> int:
        """Drop a hold without posting it and return its amount; KeyError if unknown."""
        return self.holds.pop(hold_id).amount

    def expire_holds(self, now: datetime) -> list[str]:
        """Remove holds that are no longer active and return their ids in issue order."""
        expired = [hid for hid, hold in self.holds.items() if not hold.is_active(now)]
        for hold_id in expired:
            del self.holds[hold_id]
        return sorted(expired, key=hold_number)

    def pay(self, amount: int) -> int:
        """Apply a payment and return the new balance (it may go below 0 as a credit).

        amount must be > 0, otherwise ValueError.
        """
        if amount <= 0:
            raise ValueError("payment must be positive")
        self.balance -= amount
        return self.balance

    def utilization_percent(self, now: datetime) -> int:
        """Return (balance + active holds) * 100 // limit, never below 0.

        With a limit of 0 it is 100 when anything is used and 0 otherwise.
        """
        used = max(self.balance + self.held_amount(now), 0)
        if self.limit == 0:
            return 100 if used > 0 else 0
        return used * 100 // self.limit
