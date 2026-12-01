import sqlite3
from datetime import date

import pytest

from translation.assignment import NoTranslatorAvailable, Translator, assign, finish
from translation.clients import Client
from translation.db import ClientStore
from translation.deadlines import add_business_days, delivery_date
from translation.documents import Document, count_words, repeated_words
from translation.invoices import InvoiceBook
from translation.quotes import quote_document

MONDAY = date(2026, 3, 2)


def make_doc(text: str, source: str = "en", target: str = "fr") -> Document:
    return Document("D1", "C1", source, target, text, MONDAY)


def test_word_count_ignores_tags():
    assert count_words("<p>Hello <b>dear</b> world</p>") == 3
    assert repeated_words("Close the door. Open it. Close the door.") == 3


def test_business_days_within_a_week():
    assert add_business_days(MONDAY, 3) == date(2026, 3, 5)
    assert delivery_date(MONDAY, 2000) == date(2026, 3, 4)
    assert delivery_date(MONDAY, 4000, rush=True) == date(2026, 3, 3)


def test_assignment_prefers_the_shorter_backlog():
    both_ways = {("en", "fr"), ("fr", "en")}
    ana = Translator("Ana", set(both_ways), backlog_words=5000)
    ben = Translator("Ben", set(both_ways), words_per_day=5000, backlog_words=5000)
    chosen = assign(make_doc("one two three"), [ana, ben])
    assert chosen is ben
    assert ben.backlog_words == 5003
    finish(ben, 10000)
    assert ben.backlog_words == 0
    with pytest.raises(NoTranslatorAvailable):
        assign(make_doc("hallo", "de", "en"), [ana, ben])


def test_quote_with_discount_and_minimum():
    client = Client("C1", "Acme", "ops@acme.test", discount_percent=10)
    quote = quote_document(make_doc(" ".join(["word"] * 400)), client, days_available=5)
    assert (quote.net, quote.discount, quote.total) == (4800, 480, 4320)
    small = quote_document(make_doc("just a few words"), client, days_available=5)
    assert small.total == 3500


def test_rush_quote():
    client = Client("C1", "Acme", "ops@acme.test")
    quote = quote_document(make_doc(" ".join(["word"] * 5000)), client, days_available=1)
    assert quote.rush
    assert quote.total == 90000


def test_invoice_with_vat_and_default_terms():
    client = Client("C1", "Acme", "ops@acme.test")
    quote = quote_document(make_doc(" ".join(["word"] * 400)), client, days_available=5)
    book = InvoiceBook()
    invoice = book.issue(quote, client, MONDAY)
    assert invoice.number == "INV-2026-0001"
    assert (invoice.net, invoice.vat, invoice.total) == (4800, 960, 5760)
    assert invoice.due == date(2026, 4, 1)
    assert book.outstanding("C1") == 5760
    book.mark_paid(invoice.number)
    assert book.outstanding("C1") == 0


def test_client_store_roundtrip():
    store = ClientStore(sqlite3.connect(":memory:"))
    store.save(Client("C1", "Acme Legal", "legal@acme.test", payment_terms_days=45))
    store.save(Client("C2", "Bureau Nord", "info@nord.test"))
    assert store.get("C1").payment_terms_days == 45
    assert store.get("C9") is None
    assert [c.client_id for c in store.search("acme")] == ["C1"]
    assert [c.client_id for c in store.list_all()] == ["C1", "C2"]
