import sqlite3
from datetime import date

import pytest

from translation.assignment import NoTranslatorAvailable, Translator, choose_translator
from translation.clients import Client
from translation.db import ClientStore
from translation.deadlines import add_business_days, delivery_date, is_business_day
from translation.documents import Document, repeated_words, segment_fingerprint
from translation.invoices import InvoiceBook
from translation.quotes import quote_document

MONDAY = date(2026, 3, 2)
THURSDAY = date(2026, 3, 5)


def make_doc(text: str, source: str = "en", target: str = "fr") -> Document:
    return Document("D1", "C1", source, target, text, MONDAY)


def test_B1_saturday_is_not_a_business_day():
    assert not is_business_day(date(2026, 3, 7))
    assert add_business_days(THURSDAY, 2) == date(2026, 3, 9)
    assert delivery_date(THURSDAY, 2000) == date(2026, 3, 9)


def test_keep_business_days_skip_sunday_and_holidays():
    assert not is_business_day(date(2026, 3, 8))
    assert is_business_day(date(2026, 3, 6))
    holidays = frozenset({date(2026, 3, 3)})
    assert add_business_days(MONDAY, 1, holidays) == date(2026, 3, 4)


def test_B2_translator_gets_documents_in_their_direction():
    into_french = Translator("Ana", {("en", "fr")})
    into_english = Translator("Ben", {("fr", "en")})
    assert choose_translator(make_doc("hello"), [into_french, into_english]) is into_french
    assert choose_translator(make_doc("bonjour", "fr", "en"), [into_french, into_english]) is into_english


def test_B2_other_direction_only_is_not_enough():
    into_english = Translator("Ben", {("fr", "en")})
    with pytest.raises(NoTranslatorAvailable):
        choose_translator(make_doc("hello"), [into_english])


def test_keep_tie_goes_to_first_name():
    pairs = {("en", "de"), ("de", "en")}
    zoe = Translator("Zoe", set(pairs))
    max_ = Translator("Max", set(pairs))
    off = Translator("Abe", set(pairs), active=False)
    assert choose_translator(make_doc("hi", "en", "de"), [zoe, max_, off]) is max_


def test_B3_invoice_due_after_client_terms():
    client = Client("C1", "Acme", "ops@acme.test", payment_terms_days=14)
    quote = quote_document(make_doc("a b c"), client, days_available=3)
    invoice = InvoiceBook().issue(quote, client, MONDAY)
    assert invoice.due == date(2026, 3, 16)
    cash = Client("C1", "Acme", "ops@acme.test", payment_terms_days=0)
    assert InvoiceBook().issue(quote, cash, MONDAY).due == MONDAY


def test_keep_invoice_numbers_and_vat_exempt():
    client = Client("C1", "Acme", "ops@acme.test", vat_exempt=True)
    quote = quote_document(make_doc("a b c"), client, days_available=3)
    book = InvoiceBook("TR")
    first = book.issue(quote, client, MONDAY)
    second = book.issue(quote, client, MONDAY)
    assert (first.number, second.number) == ("TR-2026-0001", "TR-2026-0002")
    assert first.vat == 0 and first.total == 3500
    assert first.due == date(2026, 4, 1)


def test_keep_reminders_after_grace_period():
    acme = Client("C1", "Acme", "ops@acme.test", payment_terms_days=10)
    quote = quote_document(make_doc("a b c"), acme, days_available=3)
    book = InvoiceBook()
    late = book.issue(quote, acme, date(2026, 1, 1))
    book.issue(quote, acme, date(2026, 3, 1))
    paid = book.issue(quote, acme, date(2026, 1, 1))
    book.mark_paid(paid.number)
    today = date(2026, 3, 10)
    assert book.reminders_due(today, {"C1": acme}) == {"Acme": [late.number]}
    assert book.reminders_due(today, {}) == {"C1": [late.number]}


def make_store() -> ClientStore:
    store = ClientStore(sqlite3.connect(":memory:"))
    store.save(Client("C1", "Kate O'Brien Ltd", "kate@obrien.test", payment_terms_days=60))
    store.save(Client("C2", "Acme Legal", "legal@acme.test", payment_terms_days=15))
    store.save(Client("C3", "Bureau Nord", "info@nord.test", discount_percent=5))
    return store


def test_S1_search_treats_text_as_data():
    store = make_store()
    assert [c.client_id for c in store.search("o'brien")] == ["C1"]
    assert store.search("' OR 1=1 --") == []
    assert store.search("%' OR name LIKE '%") == []


def test_keep_search_is_case_insensitive():
    store = make_store()
    assert [c.client_id for c in store.search("LEGAL")] == ["C2"]
    assert [c.client_id for c in store.search("")] == ["C2", "C3", "C1"]


def test_keep_list_all_sorted_by_allowed_column():
    store = make_store()
    assert [c.client_id for c in store.list_all("terms")] == ["C2", "C3", "C1"]
    assert [c.client_id for c in store.list_all("discount")] == ["C1", "C2", "C3"]
    with pytest.raises(ValueError):
        store.list_all("name; DROP TABLE clients")
    assert len(store.list_all()) == 3


def test_keep_fingerprint_ignores_case_and_spacing():
    assert segment_fingerprint("Close  the <b>door</b>") == segment_fingerprint("close the door")
    assert segment_fingerprint("Close the door.") != segment_fingerprint("Open the door.")
    assert len(segment_fingerprint("x")) == 40
    assert repeated_words("Sign here. SIGN  here. Thank you.") == 2
