import re
from datetime import date

import pytest

from subject import Voucher, VoucherBook

KEY = b"voucher-signing-key-0123456789"
TODAY = date(2026, 12, 1)
XMAS = date(2026, 12, 25)


@pytest.fixture
def book():
    return VoucherBook(KEY, {"admin"})


@pytest.fixture
def code(book):
    return book.create("admin", 20, 2, XMAS, min_order_cents=1000)


def test_code_shape_and_alphabet(book):
    codes = {book.create("admin", 10, 1, XMAS) for _ in range(200)}
    assert len(codes) == 200
    for c in codes:
        assert re.fullmatch(r"[ABCDEFGHJKLMNPQRSTUVWXYZ2-9]{8}-[0-9A-F]{6}", c)


def test_signature_check(book, code):
    assert book.is_genuine(code)
    assert book.is_genuine(" " + code.lower() + " ")
    body, sig = code.split("-")
    forged = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    assert not book.is_genuine(f"{body}-{forged}")
    assert not book.is_genuine(body)
    assert not book.is_genuine("AAAAAAAA-000000")
    assert not VoucherBook(b"other-key-000000000000", {"admin"}).is_genuine(code)


def test_create_is_admin_only(book):
    with pytest.raises(PermissionError):
        book.create("mallory", 50, 100, XMAS)
    assert book.conn.execute("SELECT COUNT(*) FROM vouchers").fetchone()[0] == 0


def test_create_limits(book):
    for percent, uses, minimum in ((0, 1, 0), (51, 1, 0), (10, 0, 0), (10, 10_001, 0), (10, 1, -1)):
        with pytest.raises(ValueError):
            book.create("admin", percent, uses, XMAS, minimum)
    assert book.get(book.create("admin", 50, 10_000, XMAS)).percent == 50


def test_get_returns_voucher(book, code):
    assert book.get(code.lower()) == Voucher(code, 20, 2, 0, 1000, XMAS, "admin", True)
    with pytest.raises(KeyError):
        book.get("AAAAAAAA-000000")


def test_get_injection_finds_nothing(book, code):
    for bad in ("x' OR '1'='1", "' OR 1=1 --", f"{code}' OR '1'='1"):
        with pytest.raises(KeyError):
            book.get(bad)


def test_redeem_discount(book, code):
    assert book.redeem(code, "alice", 4999, TODAY) == 999
    assert book.get(code).uses == 1


def test_redeem_rejects_forged_codes(book, code):
    with pytest.raises(ValueError):
        book.redeem("AAAAAAAA-000000", "alice", 5000, TODAY)
    with pytest.raises(ValueError):
        book.redeem("x' OR '1'='1", "alice", 5000, TODAY)
    assert book.get(code).uses == 0


def test_redeem_once_per_customer_and_max_uses(book, code):
    book.redeem(code, "alice", 2000, TODAY)
    with pytest.raises(ValueError):
        book.redeem(code, "alice", 2000, TODAY)
    book.redeem(code, "bob", 2000, TODAY)
    with pytest.raises(ValueError):
        book.redeem(code, "carol", 2000, TODAY)
    assert book.get(code).uses == 2


def test_redeem_expiry_inclusive(book, code):
    with pytest.raises(ValueError):
        book.redeem(code, "alice", 2000, date(2026, 12, 26))
    assert book.redeem(code, "alice", 2000, XMAS) == 400


def test_redeem_minimum_order_and_customer(book, code):
    with pytest.raises(ValueError):
        book.redeem(code, "alice", 999, TODAY)
    with pytest.raises(ValueError):
        book.redeem(code, "", 2000, TODAY)
    with pytest.raises(ValueError):
        book.redeem(code, "c" * 81, 2000, TODAY)
    assert book.redeem(code, "alice", 1000, TODAY) == 200


def test_disable_admin_only(book, code):
    with pytest.raises(PermissionError):
        book.disable("alice", code)
    assert book.get(code).active is True
    book.disable("admin", code)
    with pytest.raises(ValueError):
        book.redeem(code, "alice", 2000, TODAY)
    with pytest.raises(KeyError):
        book.disable("admin", "AAAAAAAA-000000")


def test_customer_names_with_quotes_stored_literally(book, code):
    book.redeem(code, "O'Brien", 2000, TODAY)
    book.redeem(code, "x' OR '1'='1", 3000, XMAS)
    assert book.redemptions("admin", code) == [("O'Brien", 400, TODAY), ("x' OR '1'='1", 600, XMAS)]


def test_quoted_customer_does_not_match_others(book):
    c = book.create("admin", 10, 5, XMAS)
    book.redeem(c, "alice", 1000, TODAY)
    assert book.redeem(c, "' OR 1=1 --", 1000, TODAY) == 100
    assert book.redeem(c, "alice' --", 1000, TODAY) == 100


def test_redemptions_admin_only(book, code):
    book.redeem(code, "alice", 2000, TODAY)
    with pytest.raises(PermissionError):
        book.redemptions("alice", code)
    assert book.redemptions("admin", code.lower()) == [("alice", 400, TODAY)]
    assert book.redemptions("admin", "x' OR '1'='1") == []


def test_discount_rounds_down():
    v = Voucher("C", 15, 1, 0, 0, XMAS, "admin", True)
    assert v.discount_for(999) == 149
    assert v.discount_for(0) == 0
