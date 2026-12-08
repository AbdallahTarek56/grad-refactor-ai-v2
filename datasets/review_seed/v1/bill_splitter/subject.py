"""Split a restaurant bill between diners, with tax and tip shared by consumption.

Money is integer cents. Every split uses the largest-remainder method, so
the parts always add back up to the amount being split.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def parse_amount(text: str) -> int:
    """Parse a price like '12.5', '$12.34' or ' 7 ' into cents.

    One leading '$' is allowed. More than two decimal places, a negative
    value or text that is not a number raises ValueError.
    """
    cleaned = text.strip()
    if cleaned.startswith("$"):
        cleaned = cleaned[1:]
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"not an amount: {text!r}") from None
    if value < 0:
        raise ValueError("amount cannot be negative")
    if value.as_tuple().exponent < -2:
        raise ValueError("at most two decimal places")
    return int(value * 100)


def allocate(total_cents: int, weights: list[int]) -> list[int]:
    """Split total_cents in proportion to weights; the parts sum to total_cents.

    Each part first gets the floor of its exact share; the cents left over go
    one each to the parts with the largest remainders, and on equal
    remainders to the earlier index. Raises ValueError when weights is
    empty, any weight is negative, all weights are zero, or total_cents < 0.
    """
    if not weights:
        raise ValueError("no weights")
    if total_cents < 0:
        raise ValueError("total cannot be negative")
    if any(w < 0 for w in weights):
        raise ValueError("weights cannot be negative")
    weight_sum = sum(weights)
    if weight_sum == 0:
        raise ValueError("weights are all zero")
    shares = [total_cents * w // weight_sum for w in weights]
    remainders = [total_cents * w % weight_sum for w in weights]
    left = total_cents - sum(shares)
    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for index in order[:left]:
        shares[index] += 1
    return shares


def split_evenly(total_cents: int, people: int) -> list[int]:
    """Split total_cents between `people` equal shares; earlier people get the odd cents.

    Raises ValueError when people < 1.
    """
    if people < 1:
        raise ValueError("need at least one person")
    return allocate(total_cents, [1] * people)


def percent_of(amount_cents: int, percent: str | Decimal) -> int:
    """Return percent % of amount_cents rounded half up to a whole cent.

    Raises ValueError when percent is negative.
    """
    rate = Decimal(percent)
    if rate < 0:
        raise ValueError("percent cannot be negative")
    return int((amount_cents * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


class Bill:
    """Items ordered at one table and who shared each of them."""

    def __init__(self) -> None:
        self.diners: list[str] = []
        self.items: list[tuple[str, int, list[str]]] = []

    def _find(self, name: str) -> str:
        wanted = name.strip().casefold()
        for diner in self.diners:
            if diner.casefold() == wanted:
                return diner
        raise KeyError(name)

    def add_diner(self, name: str) -> str:
        """Add a diner and return the stored name (stripped).

        Names are unique ignoring case; a duplicate or blank name raises ValueError.
        """
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("blank name")
        try:
            self._find(cleaned)
        except KeyError:
            self.diners.append(cleaned)
            return cleaned
        raise ValueError(f"duplicate diner {cleaned!r}")

    def add_item(self, name: str, price_cents: int, shared_by: list[str] | None = None) -> None:
        """Add an item shared evenly by the named diners (case-insensitive).

        shared_by=None means every diner added so far, in the order added.
        price_cents must be > 0 (ValueError); an empty sharer list or a bill
        with no diners raises ValueError; an unknown diner raises KeyError.
        """
        if price_cents <= 0:
            raise ValueError("price must be positive")
        names = list(self.diners) if shared_by is None else [self._find(n) for n in shared_by]
        if not names:
            raise ValueError("nobody shares this item")
        self.items.append((name, price_cents, names))

    def diner_subtotals(self) -> dict[str, int]:
        """Return each diner's share of the items before tax and tip.

        Each item is split with split_evenly in its sharer order. Keys are
        sorted by name ignoring case; diners who shared nothing get 0.
        """
        totals = {diner: 0 for diner in self.diners}
        for _, price, names in self.items:
            for diner, share in zip(names, split_evenly(price, len(names))):
                totals[diner] += share
        return {d: totals[d] for d in sorted(totals, key=str.casefold)}

    def settle(self, tax_percent: str = "0", tip_percent: str = "0") -> dict[str, int]:
        """Return what each diner pays: their subtotal plus a share of tax and tip.

        Tax and tip are each percent_of the bill subtotal (tip is on the
        pre-tax amount). Their sum is allocated in proportion to the diner
        subtotals. Keys are sorted like diner_subtotals. With no items every
        diner pays 0.
        """
        subtotals = self.diner_subtotals()
        bill_total = sum(subtotals.values())
        extra = percent_of(bill_total, tax_percent) + percent_of(bill_total, tip_percent)
        if bill_total == 0:
            return {name: 0 for name in subtotals}
        names = list(subtotals)
        shares = allocate(extra, [subtotals[n] for n in names])
        return {name: subtotals[name] + share for name, share in zip(names, shares)}
