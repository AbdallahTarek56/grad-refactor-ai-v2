"""Invoices for memberships, extra meeting-room hours and day passes."""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

logger = logging.getLogger(__name__)

VAT_RATE = Decimal("0.20")
CENT = Decimal("0.01")
PAYMENT_TERMS_DAYS = 14


@dataclass(frozen=True)
class InvoiceLine:
    """One charge on an invoice, net of VAT."""

    description: str
    amount: Decimal


@dataclass
class Invoice:
    """A bill sent to one member."""

    number: str
    member_id: str
    issued: date
    lines: list[InvoiceLine]
    discount_rate: Decimal = Decimal("0")
    paid: bool = False

    @property
    def due(self) -> date:
        """Last day for payment."""
        return self.issued + timedelta(days=PAYMENT_TERMS_DAYS)

    def totals(self) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """Return (subtotal, discount, vat, total).

        The discount comes off the subtotal first and VAT is charged on the
        discounted amount. Each part is rounded half up to cents.
        """
        subtotal = sum((line.amount for line in self.lines), Decimal("0"))
        discount = (subtotal * self.discount_rate).quantize(CENT, rounding=ROUND_HALF_UP)
        vat = ((subtotal - discount) * VAT_RATE).quantize(CENT, rounding=ROUND_HALF_UP)
        return subtotal, discount, vat, subtotal - discount + vat


def _split_vat(gross: Decimal) -> tuple[Decimal, Decimal]:
    """Split a VAT-inclusive price into net and VAT."""
    net = (gross / (1 + VAT_RATE)).quantize(CENT, rounding=ROUND_HALF_UP)
    return net, gross - net


class InvoiceBook:
    """Every invoice issued, numbered per month of issue."""

    def __init__(self, prefix: str = "INV") -> None:
        self._prefix = prefix
        self._invoices: dict[str, Invoice] = {}
        self._sequence: dict[str, int] = {}

    def create(
        self,
        member_id: str,
        issued: date,
        lines: list[InvoiceLine],
        discount_rate: Decimal = Decimal("0"),
    ) -> Invoice:
        """Issue an invoice; it must have at least one line and a discount below 100%."""
        if not lines:
            raise ValueError("an invoice needs at least one line")
        if not Decimal("0") <= discount_rate < 1:
            raise ValueError("discount rate must be at least 0 and below 1")
        month = f"{issued:%Y%m}"
        self._sequence[month] = self._sequence.get(month, 0) + 1
        number = f"{self._prefix}-{month}-{self._sequence[month]:04d}"
        invoice = Invoice(number, member_id, issued, list(lines), discount_rate)
        self._invoices[number] = invoice
        return invoice

    def get(self, number: str) -> Invoice:
        """Return the invoice with this number."""
        try:
            return self._invoices[number]
        except KeyError:
            raise KeyError(f"unknown invoice {number}") from None

    def mark_paid(self, number: str) -> None:
        """Record that an invoice was paid."""
        self.get(number).paid = True

    def for_member(self, member_id: str) -> list[Invoice]:
        """Invoices of one member, in the order they were issued."""
        return [i for i in self._invoices.values() if i.member_id == member_id]

    def overdue(self, member_id: str, today: date) -> list[Invoice]:
        """Unpaid invoices of a member whose due date has passed."""
        return [i for i in self.for_member(member_id) if not i.paid and i.due < today]

    def all(self) -> list[Invoice]:
        """Every invoice, in the order they were issued."""
        return list(self._invoices.values())

    def export_csv(self, path: Path) -> int:
        """Write every invoice to ``path`` and return how many were written.

        The file is written next to its destination first and moved into place, so a
        failed export never leaves a half-written file behind.
        """
        partial = path.with_name(path.name + ".part")
        try:
            with partial.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["number", "member", "issued", "total", "paid"])
                for invoice in self._invoices.values():
                    total = invoice.totals()[3]
                    row = [invoice.number, invoice.member_id, invoice.issued, total, invoice.paid]
                    writer.writerow(row)
            partial.replace(path)
        except Exception:
            logger.exception("invoice export to %s failed", path)
            partial.unlink(missing_ok=True)
            raise
        return len(self._invoices)
