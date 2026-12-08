"""Promotional vouchers: admins create discount codes, customers redeem them at checkout.

A voucher code is CODE_LENGTH characters from CODE_ALPHABET (no 0/O/1/I to avoid typos),
a dash and a SIGNATURE_LENGTH-character HMAC signature, e.g. "K7RW2MQX-3FA9C1". The
signature lets checkout reject made-up codes without a database lookup. Only admins create
or disable vouchers. A voucher gives 1 to MAX_PERCENT percent off, is valid up to and
including its expiry date, can be redeemed max_uses times in total and once per customer,
and only on orders of at least min_order_cents.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
SIGNATURE_LENGTH = 6
MAX_PERCENT = 50
MAX_USES = 10_000
MAX_CUSTOMER = 80

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS vouchers (code TEXT PRIMARY KEY, percent INTEGER, max_uses INTEGER,"
    " uses INTEGER, min_order_cents INTEGER, expires_on TEXT, created_by TEXT, active INTEGER);"
    "CREATE TABLE IF NOT EXISTS redemptions (code TEXT, customer TEXT, order_cents INTEGER,"
    " discount_cents INTEGER, redeemed_on TEXT);"
)


@dataclass(frozen=True)
class Voucher:
    code: str
    percent: int
    max_uses: int
    uses: int
    min_order_cents: int
    expires_on: date
    created_by: str
    active: bool

    def discount_for(self, order_cents: int) -> int:
        """Return the discount in cents for an order, rounded down."""
        return order_cents * self.percent // 100


class VoucherBook:
    """Vouchers and their redemptions in SQLite, codes signed with key."""

    def __init__(self, key: bytes, admins: set[str], db: str = ":memory:") -> None:
        self.key = key
        self.admins = set(admins)
        self.conn = sqlite3.connect(db)
        self.conn.executescript(SCHEMA)

    def _signature(self, body: str) -> str:
        digest = hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()
        return digest[:SIGNATURE_LENGTH].upper()

    def _require_admin(self, user: str) -> None:
        if user not in self.admins:
            raise PermissionError("only admins can manage vouchers")

    def is_genuine(self, code: str) -> bool:
        """Return True when code has the voucher shape and a correct signature (case-insensitive)."""
        body, _, signature = code.strip().upper().partition("-")
        if len(body) != CODE_LENGTH or len(signature) != SIGNATURE_LENGTH:
            return False
        return hmac.compare_digest(signature, self._signature(body))

    def create(self, admin: str, percent: int, max_uses: int, expires_on: date, min_order_cents: int = 0) -> str:
        """Create a voucher and return its signed code.

        Non-admins get PermissionError. percent outside 1..MAX_PERCENT, max_uses outside
        1..MAX_USES or a negative minimum order raises ValueError.
        """
        self._require_admin(admin)
        if not 1 <= percent <= MAX_PERCENT:
            raise ValueError(f"percent must be 1 to {MAX_PERCENT}")
        if not 1 <= max_uses <= MAX_USES:
            raise ValueError(f"max_uses must be 1 to {MAX_USES}")
        if min_order_cents < 0:
            raise ValueError("minimum order cannot be negative")
        body = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        code = f"{body}-{self._signature(body)}"
        expires = expires_on.isoformat()
        self.conn.execute(
            "INSERT INTO vouchers (code, percent, max_uses, uses, min_order_cents, expires_on, created_by, active) VALUES (?, ?, ?, 0, ?, ?, ?, 1)",
            (code, percent, max_uses, min_order_cents, expires, admin),
        )
        return code

    def get(self, code: str) -> Voucher:
        """Return the voucher stored under code (any case); KeyError when there is none."""
        code = code.strip().upper()
        row = self.conn.execute(
            "SELECT code, percent, max_uses, uses, min_order_cents, expires_on, created_by, active FROM vouchers WHERE code = ?",
            (code,),
        ).fetchone()
        if row is None:
            raise KeyError(f"unknown voucher {code!r}")
        return Voucher(*row[:5], date.fromisoformat(row[5]), row[6], bool(row[7]))

    def disable(self, admin: str, code: str) -> None:
        """Stop a voucher from being redeemed; PermissionError for non-admins, KeyError if unknown."""
        self._require_admin(admin)
        voucher = self.get(code)
        self.conn.execute("UPDATE vouchers SET active = 0 WHERE code = ?", (voucher.code,))

    def redeem(self, code: str, customer: str, order_cents: int, today: date) -> int:
        """Apply a voucher to an order and return the discount in cents.

        A forged code or an empty / too long customer raises ValueError; an unknown code
        KeyError. Disabled, expired or used-up vouchers, a second use by the same customer
        and orders below the minimum raise ValueError.
        """
        if not self.is_genuine(code):
            raise ValueError("this is not a valid voucher code")
        if not customer or len(customer) > MAX_CUSTOMER:
            raise ValueError("customer name is missing or too long")
        voucher = self.get(code)
        if not voucher.active or today > voucher.expires_on:
            raise ValueError("voucher is no longer valid")
        if voucher.uses >= voucher.max_uses:
            raise ValueError("voucher has been used up")
        if order_cents < voucher.min_order_cents:
            raise ValueError("order total is below the voucher minimum")
        if self._used_by(voucher.code, customer):
            raise ValueError("customer already used this voucher")
        discount = voucher.discount_for(order_cents)
        day = today.isoformat()
        self.conn.execute("UPDATE vouchers SET uses = uses + 1 WHERE code = ?", (voucher.code,))
        self.conn.execute(
            "INSERT INTO redemptions (code, customer, order_cents, discount_cents, redeemed_on) VALUES (?, ?, ?, ?, ?)",
            (voucher.code, customer, order_cents, discount, day),
        )
        return discount

    def _used_by(self, code: str, customer: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM redemptions WHERE code = ? AND customer = ?", (code, customer))
        return row.fetchone() is not None

    def redemptions(self, admin: str, code: str) -> list[tuple[str, int, date]]:
        """Return (customer, discount_cents, day) for every use of a voucher, in order; admins only."""
        self._require_admin(admin)
        code = code.strip().upper()
        rows = self.conn.execute(
            "SELECT customer, discount_cents, redeemed_on FROM redemptions WHERE code = ? ORDER BY rowid", (code,)
        )
        return [(customer, cents, date.fromisoformat(day)) for customer, cents, day in rows]
