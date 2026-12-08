"""Coupon engine: validates coupon codes against a cart and applies stacking rules.

All amounts are integer cents. Percentage coupons are summed in percent
points (they do not compound) and the sum is capped at MAX_STACKED_PERCENT.
Fixed coupons are added on top. The total discount never exceeds the subtotal.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date

KINDS = ("percent", "fixed")
MAX_STACKED_PERCENT = 50
DEFAULT_MAX_COUPONS = 3


def normalize_code(code: str) -> str:
    """Return the code stripped of all spaces and upper-cased ('save 10 ' -> 'SAVE10')."""
    return "".join(code.split()).upper()


def percent_of(amount_cents: int, percent: int) -> int:
    """Return percent % of amount_cents in whole cents, rounding halves up.

    percent must be within 0..100 inclusive and amount_cents must be >= 0,
    otherwise ValueError.
    """
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    if amount_cents < 0:
        raise ValueError("amount cannot be negative")
    return (amount_cents * percent + 50) // 100


def format_cents(cents: int) -> str:
    """Return cents as a decimal string with two places: 123456 -> '1234.56', -5 -> '-0.05'."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}{whole}.{part:02d}"


@dataclass(frozen=True)
class Coupon:
    code: str
    kind: str
    value: int
    min_subtotal: int = 0
    expires_on: date | None = None
    exclusive: bool = False

    def check(self, subtotal_cents: int, today: date) -> str | None:
        """Return None if the coupon can be used, otherwise the reason.

        'expired' when today is after expires_on (the expiry day itself is
        still valid); 'minimum' when the subtotal is below min_subtotal (a
        subtotal equal to the minimum qualifies). Expiry is checked first.
        """
        if self.expires_on is not None and today > self.expires_on:
            return "expired"
        if subtotal_cents < self.min_subtotal:
            return "minimum"
        return None

    def discount_on(self, subtotal_cents: int) -> int:
        """Return this coupon's discount in cents when used alone.

        A percent coupon is capped at MAX_STACKED_PERCENT percent; a fixed
        coupon never gives more than the subtotal.
        """
        if self.kind == "percent":
            return percent_of(subtotal_cents, min(self.value, MAX_STACKED_PERCENT))
        return min(self.value, subtotal_cents)


class CouponBook:
    """The set of coupons a shop has issued, keyed by normalized code."""

    def __init__(self) -> None:
        self._coupons: dict[str, Coupon] = {}

    def add(self, coupon: Coupon) -> Coupon:
        """Store the coupon under its normalized code and return the stored copy.

        Raises ValueError for an unknown kind, a percent value outside 1..100,
        a fixed value below 1 cent, or a code that is already in the book
        (compared after normalization).
        """
        if coupon.kind not in KINDS:
            raise ValueError(f"unknown kind {coupon.kind!r}")
        if coupon.kind == "percent" and not 1 <= coupon.value <= 100:
            raise ValueError("percent coupons need a value of 1..100")
        if coupon.kind == "fixed" and coupon.value < 1:
            raise ValueError("fixed coupons need at least 1 cent")
        code = normalize_code(coupon.code)
        if code in self._coupons:
            raise ValueError(f"duplicate code {code}")
        stored = replace(coupon, code=code)
        self._coupons[code] = stored
        return stored

    def get(self, code: str) -> Coupon:
        """Return the coupon for code (normalized first); KeyError if missing."""
        return self._coupons[normalize_code(code)]

    def __len__(self) -> int:
        return len(self._coupons)


@dataclass
class Quote:
    subtotal_cents: int
    discount_cents: int
    applied: list[str] = field(default_factory=list)
    rejected: list[tuple[str, str]] = field(default_factory=list)

    def total_cents(self) -> int:
        """Return subtotal minus discount."""
        return self.subtotal_cents - self.discount_cents


def apply_coupons(
    subtotal_cents: int,
    codes: list[str],
    book: CouponBook,
    today: date,
    max_coupons: int = DEFAULT_MAX_COUPONS,
) -> Quote:
    """Apply codes in the given order and return a Quote.

    Each code is normalized. A rejected code is recorded as (code, reason)
    in order, with reason one of: 'duplicate' (code already seen in this
    call), 'unknown', 'expired', 'minimum', 'exclusive' (an exclusive coupon
    when something is already applied, or anything after an exclusive coupon)
    and 'limit' (max_coupons already applied). Raises ValueError when
    subtotal_cents is negative.
    """
    if subtotal_cents < 0:
        raise ValueError("subtotal cannot be negative")
    quote = Quote(subtotal_cents, 0)
    seen: set[str] = set()
    exclusive_used = False
    percent_points = 0
    fixed_total = 0
    for raw in codes:
        code = normalize_code(raw)
        if code in seen:
            quote.rejected.append((code, "duplicate"))
            continue
        seen.add(code)
        try:
            coupon = book.get(code)
        except KeyError:
            quote.rejected.append((code, "unknown"))
            continue
        reason = coupon.check(subtotal_cents, today)
        if reason is None and (exclusive_used or (coupon.exclusive and quote.applied)):
            reason = "exclusive"
        if reason is None and len(quote.applied) >= max_coupons:
            reason = "limit"
        if reason is not None:
            quote.rejected.append((code, reason))
            continue
        quote.applied.append(code)
        exclusive_used = coupon.exclusive
        if coupon.kind == "percent":
            percent_points += coupon.value
        else:
            fixed_total += coupon.value
    percent_points = min(percent_points, MAX_STACKED_PERCENT)
    discount = percent_of(subtotal_cents, percent_points) + fixed_total
    quote.discount_cents = min(discount, subtotal_cents)
    return quote


def best_single(subtotal_cents: int, codes: list[str], book: CouponBook, today: date) -> str | None:
    """Return the normalized code giving the largest discount when used alone.

    Unknown and unusable codes are skipped. Ties go to the alphabetically
    first code. Returns None when no code is usable.
    """
    best: tuple[int, str] | None = None
    for raw in codes:
        code = normalize_code(raw)
        try:
            coupon = book.get(code)
        except KeyError:
            continue
        if coupon.check(subtotal_cents, today) is not None:
            continue
        amount = coupon.discount_on(subtotal_cents)
        if best is None or amount > best[0] or (amount == best[0] and code < best[1]):
            best = (amount, code)
    return None if best is None else best[1]
