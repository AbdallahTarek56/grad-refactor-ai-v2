from datetime import date

import pytest

from subject import (
    Coupon,
    CouponBook,
    Quote,
    apply_coupons,
    best_single,
    format_cents,
    normalize_code,
    percent_of,
)

TODAY = date(2026, 12, 1)


@pytest.fixture
def book():
    b = CouponBook()
    b.add(Coupon("save10", "percent", 10))
    b.add(Coupon("SAVE25", "percent", 25, min_subtotal=5000))
    b.add(Coupon("THIRTY", "percent", 30))
    b.add(Coupon("FIVE", "fixed", 500))
    b.add(Coupon("BIG", "fixed", 3000, min_subtotal=10000))
    b.add(Coupon("VIP", "percent", 30, exclusive=True))
    b.add(Coupon("OLD", "percent", 15, expires_on=date(2026, 11, 30)))
    return b


def test_normalize_code():
    assert normalize_code(" save 10 ") == "SAVE10"
    assert normalize_code("Vip") == "VIP"


def test_percent_of_rounds_half_up():
    assert percent_of(1999, 10) == 200
    assert percent_of(1005, 10) == 101
    assert percent_of(1004, 10) == 100
    assert percent_of(1000, 0) == 0
    assert percent_of(1000, 100) == 1000


def test_percent_of_errors():
    with pytest.raises(ValueError):
        percent_of(1000, 101)
    with pytest.raises(ValueError):
        percent_of(1000, -1)
    with pytest.raises(ValueError):
        percent_of(-1, 10)


def test_format_cents():
    assert format_cents(123456) == "1234.56"
    assert format_cents(5) == "0.05"
    assert format_cents(-5) == "-0.05"
    assert format_cents(0) == "0.00"


def test_check_minimum_boundary(book):
    coupon = book.get("SAVE25")
    assert coupon.check(5000, TODAY) is None
    assert coupon.check(4999, TODAY) == "minimum"


def test_check_expiry_boundary(book):
    coupon = book.get("old")
    assert coupon.check(100, date(2026, 11, 30)) is None
    assert coupon.check(100, date(2026, 12, 1)) == "expired"


def test_check_expiry_before_minimum():
    coupon = Coupon("X", "fixed", 100, min_subtotal=1000, expires_on=date(2026, 1, 1))
    assert coupon.check(10, date(2026, 1, 2)) == "expired"


def test_book_add_validation(book):
    with pytest.raises(ValueError):
        book.add(Coupon("Save10", "fixed", 100))
    with pytest.raises(ValueError):
        book.add(Coupon("A", "bogus", 10))
    with pytest.raises(ValueError):
        book.add(Coupon("B", "percent", 0))
    with pytest.raises(ValueError):
        book.add(Coupon("C", "percent", 101))
    with pytest.raises(ValueError):
        book.add(Coupon("D", "fixed", 0))
    assert book.add(Coupon("e e", "percent", 100)).code == "EE"
    assert book.add(Coupon("F", "fixed", 1)).value == 1
    assert len(book) == 9


def test_book_get_unknown(book):
    assert book.get(" save10").code == "SAVE10"
    with pytest.raises(KeyError):
        book.get("NOPE")


def test_percent_plus_fixed(book):
    quote = apply_coupons(8000, ["save10", "FIVE"], book, TODAY)
    assert quote.discount_cents == 1300
    assert quote.total_cents() == 6700
    assert quote.applied == ["SAVE10", "FIVE"]
    assert quote.rejected == []


def test_percents_add_and_duplicates_rejected(book):
    quote = apply_coupons(8000, ["SAVE10", "SAVE25", "save10"], book, TODAY)
    assert quote.discount_cents == 2800
    assert quote.rejected == [("SAVE10", "duplicate")]


def test_stacked_percent_cap(book):
    quote = apply_coupons(8000, ["SAVE25", "THIRTY"], book, TODAY)
    assert quote.discount_cents == 4000
    assert quote.applied == ["SAVE25", "THIRTY"]


def test_minimum_and_expiry_rejections(book):
    quote = apply_coupons(4999, ["SAVE25", "OLD", "NOPE"], book, TODAY)
    assert quote.rejected == [("SAVE25", "minimum"), ("OLD", "expired"), ("NOPE", "unknown")]
    assert quote.discount_cents == 0
    assert apply_coupons(5000, ["SAVE25"], book, TODAY).discount_cents == 1250


def test_exclusive_first_blocks_rest(book):
    quote = apply_coupons(10000, ["VIP", "FIVE"], book, TODAY)
    assert quote.applied == ["VIP"]
    assert quote.rejected == [("FIVE", "exclusive")]
    assert quote.discount_cents == 3000


def test_exclusive_after_other_is_rejected(book):
    quote = apply_coupons(10000, ["FIVE", "VIP"], book, TODAY)
    assert quote.applied == ["FIVE"]
    assert quote.rejected == [("VIP", "exclusive")]
    assert quote.discount_cents == 500


def test_coupon_limit(book):
    quote = apply_coupons(8000, ["SAVE10", "FIVE", "SAVE25"], book, TODAY, max_coupons=2)
    assert quote.applied == ["SAVE10", "FIVE"]
    assert quote.rejected == [("SAVE25", "limit")]
    assert quote.discount_cents == 1300
    full = apply_coupons(8000, ["SAVE10", "FIVE", "SAVE25"], book, TODAY)
    assert full.discount_cents == 3300


def test_discount_capped_at_subtotal(book):
    quote = apply_coupons(400, ["FIVE"], book, TODAY)
    assert quote.discount_cents == 400
    assert quote.total_cents() == 0


def test_empty_codes_and_negative_subtotal(book):
    quote = apply_coupons(8000, [], book, TODAY)
    assert quote.discount_cents == 0
    assert quote.applied == []
    with pytest.raises(ValueError):
        apply_coupons(-1, ["FIVE"], book, TODAY)


def test_best_single(book):
    assert best_single(8000, ["SAVE10", "FIVE", "SAVE25", "BIG"], book, TODAY) == "SAVE25"
    assert best_single(12000, ["save25", "big"], book, TODAY) == "BIG"
    assert best_single(12000, ["NOPE", "OLD"], book, TODAY) is None
    assert best_single(8000, [], book, TODAY) is None


def test_discount_on_caps_single_percent():
    coupon = Coupon("HUGE", "percent", 80)
    assert coupon.discount_on(1000) == 500
    assert Coupon("F", "fixed", 700).discount_on(500) == 500


def test_quotes_do_not_share_lists():
    a = Quote(100, 0)
    b = Quote(100, 0)
    a.applied.append("X")
    assert b.applied == []
