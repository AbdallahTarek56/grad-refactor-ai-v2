"""Invoices for delivered documents and the overdue list.

Amounts are in euro cents.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from translation.clients import DEFAULT_TERMS_DAYS, Client
from translation.quotes import Quote

VAT_PERCENT = 20
REMINDER_GRACE_DAYS = 7


@dataclass
class Invoice:
    """One invoice, for one quoted document."""

    number: str
    client_id: str
    doc_id: str
    issued: date
    due: date
    net: int
    vat: int
    paid: bool = False

    @property
    def total(self) -> int:
        """Net amount plus VAT."""
        return self.net + self.vat


class InvoiceBook:
    """Every invoice issued by the agency, numbered in sequence."""

    def __init__(self, prefix: str = "INV") -> None:
        self.prefix = prefix
        self._invoices: list[Invoice] = []
        self._next_number = 1

    def issue(self, quote: Quote, client: Client, issued: date) -> Invoice:
        """Invoice an accepted quote.

        VAT at VAT_PERCENT is added unless the client is VAT exempt, rounded
        half up to the cent. The invoice is due when the client's payment
        terms have run from the issue date. Numbers look like INV-2026-0001.
        """
        if quote.client_id != client.client_id:
            raise ValueError("quote belongs to another client")
        vat = 0 if client.vat_exempt else (quote.total * VAT_PERCENT + 50) // 100
        due = issued + timedelta(days=client.payment_terms_days)
        number = f"{self.prefix}-{issued.year}-{self._next_number:04d}"
        self._next_number += 1
        invoice = Invoice(number, client.client_id, quote.doc_id, issued, due, quote.total, vat)
        self._invoices.append(invoice)
        return invoice

    def get(self, number: str) -> Invoice:
        """Return an invoice by number, raising KeyError when unknown."""
        for invoice in self._invoices:
            if invoice.number == number:
                return invoice
        raise KeyError(number)

    def mark_paid(self, number: str) -> None:
        """Record the payment of an invoice."""
        self.get(number).paid = True

    def outstanding(self, client_id: str) -> int:
        """Total still owed by a client over all unpaid invoices."""
        return sum(i.total for i in self._invoices if i.client_id == client_id and not i.paid)

    def reminders_due(self, today: date, clients: dict[str, Client]) -> dict[str, list[str]]:
        """Unpaid invoices more than REMINDER_GRACE_DAYS past due, by client name.

        Names are sorted; an invoice whose client is unknown is listed under
        its client id. Credit notes (zero or negative totals) never get a
        reminder.
        """
        result: dict[str, list[str]] = {}
        for invoice in self._invoices:
            if not invoice.paid:
                if (today - invoice.due).days > REMINDER_GRACE_DAYS:
                    if invoice.total > 0:
                        client = clients.get(invoice.client_id)
                        if client is not None:
                            name = client.name
                        else:
                            name = invoice.client_id
                        if name in result:
                            result[name].append(invoice.number)
                        else:
                            result[name] = [invoice.number]
        return dict(sorted(result.items()))
