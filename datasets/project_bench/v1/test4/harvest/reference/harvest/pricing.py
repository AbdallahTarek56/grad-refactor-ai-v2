"""The farm's price list, kept in SQLite, and invoice arithmetic."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    crop TEXT NOT NULL,
    grade TEXT NOT NULL,
    price_per_kg TEXT NOT NULL,
    PRIMARY KEY (crop, grade)
)
"""


class PriceList:
    """Prices per kilogram for each crop and grade."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.execute(SCHEMA)

    @classmethod
    def in_memory(cls) -> PriceList:
        """A price list that lives only as long as the process."""
        return cls(sqlite3.connect(":memory:"))

    def set_price(self, crop: str, grade: str, price_per_kg: Decimal) -> None:
        """Add or replace the price of one crop and grade."""
        self.conn.execute(
            "INSERT INTO prices (crop, grade, price_per_kg) VALUES (?, ?, ?) "
            "ON CONFLICT (crop, grade) DO UPDATE SET price_per_kg = excluded.price_per_kg",
            (crop, grade, str(price_per_kg)),
        )
        self.conn.commit()

    def price(self, crop: str, grade: str) -> Decimal:
        """Price per kilogram; KeyError when the crop and grade are not listed."""
        row = self.conn.execute(
            "SELECT price_per_kg FROM prices WHERE crop = ? AND grade = ?", (crop, grade)
        ).fetchone()
        if row is None:
            raise KeyError(f"no price for {crop} {grade}")
        return Decimal(row[0])

    def prices_for_crop(self, crop: str) -> dict[str, Decimal]:
        """Every graded price of one crop, keyed by grade, for the price board search."""
        rows = self.conn.execute(
            "SELECT grade, price_per_kg FROM prices WHERE crop = ? ORDER BY grade", (crop,)
        ).fetchall()
        return {grade: Decimal(price) for grade, price in rows}

    def price_board(self, crops: Sequence[str]) -> list[tuple[str, str, Decimal]]:
        """(crop, grade, price) rows for the listed crops, by crop then grade."""
        if not crops:
            return []
        placeholders = ", ".join("?" for _ in crops)
        query = (
            "SELECT crop, grade, price_per_kg FROM prices "
            f"WHERE crop IN ({placeholders}) ORDER BY crop, grade"
        )
        rows = self.conn.execute(query, tuple(crops)).fetchall()
        return [(crop, grade, Decimal(price)) for crop, grade, price in rows]


def line_total(price_per_kg: Decimal, kg: Decimal) -> Decimal:
    """Price of an order line, rounded to the cent with halves rounded up."""
    return (price_per_kg * kg).quantize(CENT, rounding=ROUND_HALF_UP)


def apply_discount(total: Decimal, percent: Decimal) -> Decimal:
    """A total less a percentage discount, rounded to the cent with halves up."""
    if not 0 <= percent <= 100:
        raise ValueError(f"discount out of range: {percent}")
    return (total * (100 - percent) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
