from decimal import Decimal

import pytest

from subject import Invoice, InvoiceLine, normalize_tax_code, rounding_drift, to_money


def test_to_money_rounds_half_up():
    assert to_money("1.005") == Decimal("1.01")
    assert to_money("1.004") == Decimal("1.00")
    assert str(to_money(3)) == "3.00"
    assert to_money(" 2.5 ") == Decimal("2.50")


def test_to_money_rejects_float_and_garbage():
    with pytest.raises(TypeError):
        to_money(1.5)
    with pytest.raises(ValueError):
        to_money("abc")


def test_normalize_tax_code():
    assert normalize_tax_code("  std ") == "STD"
    assert normalize_tax_code("Red") == "RED"
    with pytest.raises(ValueError):
        normalize_tax_code("   ")


def test_line_net_with_discount_and_tax():
    line = InvoiceLine("pens", 3, Decimal("9.99"), "STD", Decimal("10"))
    assert line.net_amount() == Decimal("26.97")
    assert line.tax_amount(Decimal("20")) == Decimal("5.39")


def test_line_tax_rounds_half_up():
    line = InvoiceLine("clip", 1, Decimal("0.10"), "RED")
    assert line.tax_amount(Decimal("5")) == Decimal("0.01")


def test_add_line_returns_index_and_stores_normalized():
    inv = Invoice()
    assert inv.add_line("  paper  ", 2, "3.00") == 0
    assert inv.add_line("ink", 1, "4.00", " red ") == 1
    assert inv.lines[0].description == "paper"
    assert inv.lines[0].net_amount() == Decimal("6.00")
    assert inv.lines[1].tax_code == "RED"


def test_add_line_quantity_boundary():
    inv = Invoice()
    with pytest.raises(ValueError):
        inv.add_line("x", 0, "1.00")
    assert inv.add_line("x", 1, "1.00") == 0


def test_add_line_price_boundary():
    inv = Invoice()
    with pytest.raises(ValueError):
        inv.add_line("x", 1, "-0.01")
    inv.add_line("free", 1, "0")
    assert inv.subtotal() == Decimal("0.00")


def test_add_line_discount_boundaries():
    inv = Invoice()
    inv.add_line("all off", 1, "10.00", "STD", "100")
    inv.add_line("none off", 1, "10.00", "STD", "0")
    assert inv.lines[0].net_amount() == Decimal("0.00")
    assert inv.lines[1].net_amount() == Decimal("10.00")
    with pytest.raises(ValueError):
        inv.add_line("x", 1, "10.00", "STD", "100.01")
    with pytest.raises(ValueError):
        inv.add_line("x", 1, "10.00", "STD", "-1")
    assert len(inv.lines) == 2


def test_add_line_unknown_code():
    inv = Invoice()
    with pytest.raises(KeyError):
        inv.add_line("x", 1, "1.00", "XX")
    assert inv.lines == []


def test_remove_line_bounds():
    inv = Invoice()
    inv.add_line("a", 1, "1.00")
    inv.add_line("b", 1, "2.00")
    with pytest.raises(IndexError):
        inv.remove_line(-1)
    with pytest.raises(IndexError):
        inv.remove_line(2)
    removed = inv.remove_line(0)
    assert removed.description == "a"
    assert [l.description for l in inv.lines] == ["b"]
    inv.remove_line(0)
    assert inv.lines == []


def test_empty_invoice_totals():
    inv = Invoice()
    assert str(inv.subtotal()) == "0.00"
    assert str(inv.total_tax()) == "0.00"
    assert inv.total() == Decimal("0.00")
    assert inv.tax_breakdown() == {}
    assert inv.lines_above("0") == []
    assert rounding_drift(inv) == Decimal("0.00")


def test_totals_and_breakdown_order():
    inv = Invoice()
    inv.add_line("food", 1, "5.00", "ZERO")
    inv.add_line("desk", 2, "10.00", "STD")
    inv.add_line("book", 1, "0.10", "RED")
    assert inv.subtotal() == Decimal("25.10")
    assert inv.total_tax() == Decimal("4.01")
    assert inv.total() == Decimal("29.11")
    breakdown = inv.tax_breakdown()
    assert list(breakdown) == ["RED", "STD", "ZERO"]
    assert breakdown == {"RED": Decimal("0.01"), "STD": Decimal("4.00"), "ZERO": Decimal("0.00")}


def test_breakdown_sums_same_code():
    inv = Invoice()
    inv.add_line("a", 1, "10.00", "STD")
    inv.add_line("b", 1, "5.00", "STD")
    assert inv.tax_breakdown() == {"STD": Decimal("3.00")}


def test_per_line_rounding_and_drift():
    inv = Invoice()
    for name in ("a", "b", "c"):
        inv.add_line(name, 1, "0.13", "STD")
    assert inv.total_tax() == Decimal("0.09")
    assert rounding_drift(inv) == Decimal("0.01")


def test_drift_zero_when_no_fractions():
    inv = Invoice()
    inv.add_line("a", 1, "10.00", "STD")
    inv.add_line("b", 2, "1.00", "RED")
    assert rounding_drift(inv) == Decimal("0.00")


def test_lines_above_is_strict():
    inv = Invoice()
    inv.add_line("a", 1, "10.00", "STD")
    inv.add_line("b", 1, "10.00", "ZERO")
    inv.add_line("c", 1, "12.01", "ZERO")
    assert inv.lines_above("12.00") == ["c"]
    assert inv.lines_above("11.99") == ["a", "c"]
    assert inv.lines_above("10") == ["a", "c"]
    assert inv.lines_above("9.99") == ["a", "b", "c"]


def test_custom_rates_are_normalized():
    inv = Invoice({"std": 10})
    assert inv.rates == {"STD": Decimal("10")}
    inv.add_line("x", 1, "1.05", "Std")
    assert inv.total_tax() == Decimal("0.11")
    with pytest.raises(KeyError):
        inv.add_line("y", 1, "1.00", "RED")


def test_invoices_do_not_share_lines():
    first = Invoice()
    second = Invoice()
    first.add_line("a", 1, "1.00")
    assert second.lines == []
    assert second.subtotal() == Decimal("0.00")


def test_quantity_times_price_not_swapped():
    inv = Invoice()
    inv.add_line("x", 4, "2.50", "ZERO")
    assert inv.total() == Decimal("10.00")
    inv2 = Invoice()
    inv2.add_line("x", 3, "0.50", "RED")
    assert inv2.subtotal() == Decimal("1.50")
    assert inv2.total_tax() == Decimal("0.08")
