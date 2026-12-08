from datetime import date
from decimal import Decimal

import pytest

from subject import (
    Decision,
    Purchase,
    days_since_delivery,
    denial_reasons,
    evaluate,
    normalize_category,
    returned_value,
    summarize,
)

DELIVERED = date(2026, 11, 1)


def D(text):
    return Decimal(text)


def tv(**changes):
    base = dict(
        order_id="o1",
        category=" Electronics ",
        unit_price=D("199.99"),
        quantity=2,
        purchased_on=date(2026, 10, 28),
        delivered_on=DELIVERED,
    )
    base.update(changes)
    return Purchase(**base)


def test_normalize_category():
    assert normalize_category("Gift-Card") == "gift card"
    assert normalize_category("  gift   card ") == "gift card"
    assert normalize_category("HOME_GOODS") == "home goods"


def test_returned_value_restocking():
    assert returned_value(tv(), 1, opened=False) == D("199.99")
    assert returned_value(tv(), 1, opened=True) == D("169.99")
    assert returned_value(tv(), 2, opened=True) == D("339.98")
    assert returned_value(tv(category="books"), 2, opened=True) == D("399.98")
    assert returned_value(tv(category="Appliances"), 1, opened=True) == D("169.99")


def test_days_since_delivery():
    assert days_since_delivery(tv(), date(2026, 12, 1)) == 30
    assert days_since_delivery(tv(), DELIVERED) == 0
    with pytest.raises(ValueError):
        days_since_delivery(tv(), date(2026, 10, 31))
    with pytest.raises(ValueError):
        days_since_delivery(tv(delivered_on=None), DELIVERED)


def test_refund_window_boundary():
    assert evaluate(tv(), date(2026, 12, 1), 1) == Decision("refund", D("199.99"), "within window")
    assert evaluate(tv(), date(2026, 12, 2), 1) == Decision("store_credit", D("199.99"), "store credit")


def test_restocking_fee_in_window():
    assert evaluate(tv(), date(2026, 11, 10), 1, opened=True) == Decision("refund", D("169.99"), "restocking fee")
    assert evaluate(tv(), date(2026, 11, 10), 2, opened=True).amount == D("339.98")


def test_store_credit_window_boundary():
    assert evaluate(tv(), date(2026, 12, 31), 1).outcome == "store_credit"
    assert evaluate(tv(), date(2027, 1, 1), 1) == Decision("denied", D("0.00"), "window closed")


def test_store_credit_applies_restocking():
    assert evaluate(tv(), date(2026, 12, 15), 1, opened=True) == Decision("store_credit", D("169.99"), "store credit")


def test_quantity_bounds():
    with pytest.raises(ValueError):
        evaluate(tv(), date(2026, 11, 10), 0)
    with pytest.raises(ValueError):
        evaluate(tv(), date(2026, 11, 10), 3)
    assert evaluate(tv(), date(2026, 11, 10), 2).amount == D("399.98")


def test_undelivered_refunded_in_full():
    purchase = tv(delivered_on=None, final_sale=True, category="digital")
    assert evaluate(purchase, date(2027, 6, 1), 2) == Decision("refund", D("399.98"), "not delivered")


def test_today_before_delivery_raises():
    with pytest.raises(ValueError):
        evaluate(tv(), date(2026, 10, 30), 1)


def test_defective_overrides_until_store_credit_window():
    assert evaluate(tv(final_sale=True), date(2026, 12, 31), 1, opened=True, defective=True) == Decision(
        "refund", D("199.99"), "defective"
    )
    assert evaluate(tv(), date(2027, 1, 1), 1, defective=True) == Decision("denied", D("0.00"), "window closed")


def test_non_refundable_category():
    assert evaluate(tv(category="Gift-Card"), date(2026, 11, 2), 1) == Decision(
        "denied", D("0.00"), "non-refundable category"
    )
    assert evaluate(tv(category="perishable", final_sale=True), date(2026, 11, 2), 1).reason == "non-refundable category"


def test_final_sale_denied():
    assert evaluate(tv(category="clothing", final_sale=True), date(2026, 11, 2), 1) == Decision(
        "denied", D("0.00"), "final sale"
    )


def test_full_amount_rounding():
    purchase = tv(unit_price=D("0.335"), quantity=3, delivered_on=None)
    assert evaluate(purchase, DELIVERED, 3).amount == D("1.01")
    assert evaluate(purchase, DELIVERED, 1).amount == D("0.34")


def test_summarize():
    decisions = [
        Decision("refund", D("10.00"), "within window"),
        Decision("refund", D("5.50"), "defective"),
        Decision("store_credit", D("7.25"), "store credit"),
        Decision("denied", D("0.00"), "final sale"),
    ]
    result = summarize(decisions)
    assert list(result) == ["refund", "store_credit", "denied"]
    assert result == {"refund": D("15.50"), "store_credit": D("7.25"), "denied": D("0.00")}


def test_summarize_empty():
    assert summarize([]) == {"refund": D("0.00"), "store_credit": D("0.00"), "denied": D("0.00")}


def test_denial_reasons():
    decisions = [
        Decision("denied", D("0"), "window closed"),
        Decision("denied", D("0"), "final sale"),
        Decision("refund", D("1"), "within window"),
        Decision("denied", D("0"), "window closed"),
        Decision("denied", D("0"), "digital"),
    ]
    assert denial_reasons(decisions) == [("window closed", 2), ("digital", 1), ("final sale", 1)]
    assert denial_reasons([]) == []


def test_evaluate_does_not_change_purchase():
    purchase = tv()
    evaluate(purchase, date(2026, 11, 10), 1, opened=True)
    assert purchase.quantity == 2
    assert purchase.unit_price == D("199.99")
