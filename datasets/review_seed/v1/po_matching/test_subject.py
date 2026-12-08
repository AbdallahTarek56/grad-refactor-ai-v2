from decimal import Decimal

import pytest

from subject import (
    InvoiceLine,
    MatchResult,
    POLine,
    PurchaseOrder,
    item_code,
    match_line,
    price_variance_percent,
    three_way_match,
)


def D(text):
    return Decimal(text)


@pytest.fixture
def po():
    order = PurchaseOrder(" PO-1 ")
    order.add_line("bolt", 100, D("0.50"))
    order.add_line("NUT", 200, D("0.20"))
    order.add_line(" washer ", 50, D("1.00"))
    order.receive("BOLT", 60)
    order.receive("bolt", 40)
    order.receive("nut", 150)
    order.receive("washer", 50)
    return order


def test_item_code():
    assert item_code(" bolt ") == "BOLT"
    with pytest.raises(ValueError):
        item_code("  ")


def test_price_variance_percent():
    assert price_variance_percent(D("0.50"), D("0.51")) == D("2")
    assert price_variance_percent(D("0.50"), D("0.49")) == D("2")
    assert price_variance_percent(D("4"), D("5")) == D("25")
    assert price_variance_percent(D("5"), D("4")) == D("20")
    with pytest.raises(ValueError):
        price_variance_percent(D("0"), D("1"))


def test_add_line_validation(po):
    assert po.number == "PO-1"
    assert po.lines["WASHER"] == POLine("WASHER", 50, D("1.00"))
    with pytest.raises(ValueError):
        po.add_line("Bolt", 1, D("1"))
    with pytest.raises(ValueError):
        po.add_line("gear", 0, D("1"))
    with pytest.raises(ValueError):
        po.add_line("gear", 1, D("0"))
    assert len(po.lines) == 3


def test_receive_accumulates(po):
    assert po.received == {"BOLT": 100, "NUT": 150, "WASHER": 50}


def test_receive_limits():
    order = PurchaseOrder("PO-2")
    order.add_line("A", 10, D("1"))
    assert order.receive("a", 9) == 9
    with pytest.raises(ValueError):
        order.receive("a", 2)
    assert order.receive("a", 1) == 10
    with pytest.raises(ValueError):
        order.receive("a", 0)
    with pytest.raises(KeyError):
        order.receive("b", 1)
    assert order.received["A"] == 10


def test_outstanding(po):
    assert po.outstanding() == {"NUT": 50}
    order = PurchaseOrder("PO-3")
    order.add_line("z", 5, D("1"))
    order.add_line("a", 3, D("1"))
    assert order.outstanding() == {"A": 3, "Z": 5}


def test_match_line_clean():
    line = POLine("A", 10, D("2.00"))
    assert match_line(line, 10, InvoiceLine("A", 10, D("2.04"))) == []
    assert match_line(line, 10, InvoiceLine("A", 10, D("1.96"))) == []


def test_match_line_price_tolerance_boundary():
    line = POLine("A", 10, D("2.00"))
    assert match_line(line, 10, InvoiceLine("A", 10, D("2.0401"))) == ["PRICE_VARIANCE"]
    assert match_line(line, 10, InvoiceLine("A", 10, D("1.9599"))) == ["PRICE_VARIANCE"]
    assert match_line(line, 10, InvoiceLine("A", 10, D("2.10")), D("5")) == []
    assert match_line(line, 10, InvoiceLine("A", 10, D("2.11")), D("5")) == ["PRICE_VARIANCE"]


def test_match_line_quantities():
    line = POLine("A", 10, D("2.00"))
    assert match_line(line, 8, InvoiceLine("A", 8, D("2"))) == []
    assert match_line(line, 8, InvoiceLine("A", 9, D("2"))) == ["QTY_OVER_RECEIVED"]
    assert match_line(line, 10, InvoiceLine("A", 11, D("2"))) == ["QTY_OVER_RECEIVED", "QTY_OVER_ORDERED"]
    assert match_line(line, 10, InvoiceLine("A", 11, D("3"))) == [
        "QTY_OVER_RECEIVED",
        "QTY_OVER_ORDERED",
        "PRICE_VARIANCE",
    ]


def test_three_way_match_mixed(po):
    invoice = [
        InvoiceLine("washer", 50, D("1.03")),
        InvoiceLine("BOLT", 100, D("0.51")),
        InvoiceLine("nut", 160, D("0.20")),
        InvoiceLine("gear", 1, D("5")),
    ]
    result = three_way_match(po, invoice)
    assert result.exceptions == {
        "BOLT": [],
        "GEAR": ["NOT_ON_PO"],
        "NUT": ["QTY_OVER_RECEIVED"],
        "WASHER": ["PRICE_VARIANCE"],
    }
    assert list(result.exceptions) == ["BOLT", "GEAR", "NUT", "WASHER"]
    assert result.approved() is False
    assert result.amount_approved == D("51.00")
    assert result.variance_total == D("2.50")


def test_three_way_match_all_clean(po):
    invoice = [InvoiceLine("bolt", 100, D("0.50")), InvoiceLine("nut", 150, D("0.199"))]
    result = three_way_match(po, invoice)
    assert result.approved() is True
    assert result.amount_approved == D("79.85")
    assert result.variance_total == D("-0.15")


def test_three_way_match_custom_tolerance(po):
    invoice = [InvoiceLine("washer", 50, D("1.03"))]
    assert three_way_match(po, invoice, D("3")).approved() is True
    assert three_way_match(po, invoice, D("2.99")).approved() is False


def test_three_way_match_over_ordered(po):
    result = three_way_match(po, [InvoiceLine("nut", 210, D("0.20"))])
    assert result.exceptions == {"NUT": ["QTY_OVER_RECEIVED", "QTY_OVER_ORDERED"]}
    assert result.amount_approved == D("0.00")


def test_duplicate_invoice_item(po):
    with pytest.raises(ValueError):
        three_way_match(po, [InvoiceLine("bolt", 1, D("0.5")), InvoiceLine(" BOLT ", 1, D("0.5"))])


def test_empty_invoice_not_approved(po):
    result = three_way_match(po, [])
    assert result.exceptions == {}
    assert result.approved() is False
    assert result.amount_approved == D("0.00")


def test_not_on_po_only(po):
    result = three_way_match(po, [InvoiceLine("gear", 2, D("5"))])
    assert result.approved() is False
    assert result.variance_total == D("0.00")


def test_results_do_not_share_state():
    a = MatchResult()
    b = MatchResult()
    a.exceptions["X"] = []
    assert b.exceptions == {}


def test_orders_do_not_share_lines():
    a = PurchaseOrder("A")
    b = PurchaseOrder("B")
    a.add_line("x", 1, D("1"))
    assert b.lines == {}
    assert b.received == {}
