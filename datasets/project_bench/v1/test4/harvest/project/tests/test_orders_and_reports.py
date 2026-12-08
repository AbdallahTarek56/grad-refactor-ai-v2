from datetime import date
from decimal import Decimal

import pytest

from harvest.models import Field, HarvestEntry, Lot, MarketOrder, OrderLine
from harvest.orders import (
    ShortStock,
    allocate,
    crates_needed,
    fill_order,
    invoice_total,
    packed_weight_kg,
)
from harvest.pricing import PriceList
from harvest.reports import crop_summary, daily_log, field_summary, stock_report, yield_per_hectare


def lots() -> list[Lot]:
    return [
        Lot("L2", "tomato", "I", date(2026, 8, 5), 300.0, 0.04, 100.0),
        Lot("L1", "tomato", "extra", date(2026, 8, 1), 100.0, 0.01, 130.0),
        Lot("L3", "tomato", "II", date(2026, 7, 30), 400.0, 0.08, 70.0),
    ]


def test_allocate_takes_oldest_qualifying_lot():
    stock = lots()
    picks = allocate(OrderLine("tomato", "I", 60.0), stock)
    assert [(p.lot_id, p.kg) for p in picks] == [("L1", 60.0)]
    assert [lot.remaining_kg for lot in stock] == [300.0, 40.0, 400.0]


def test_allocate_short_stock_touches_nothing():
    stock = lots()
    with pytest.raises(ShortStock):
        allocate(OrderLine("tomato", "extra", 150.0), stock)
    assert [lot.remaining_kg for lot in stock] == [300.0, 100.0, 400.0]


def test_fill_order_is_all_or_nothing():
    stock = lots()
    order = MarketOrder("o1", "Green Stall", [
        OrderLine("tomato", "II", 50.0),
        OrderLine("tomato", "extra", 500.0),
    ])
    with pytest.raises(ShortStock):
        fill_order(order, stock)
    assert [lot.remaining_kg for lot in stock] == [300.0, 100.0, 400.0]


def test_invoice_total_and_volume_discount():
    prices = PriceList.in_memory()
    prices.set_price("tomato", "I", Decimal("2.00"))
    prices.set_price("apple", "II", Decimal("1.10"))
    small = MarketOrder("o1", "Corner Shop", [OrderLine("tomato", "I", 40.0)])
    assert invoice_total(small, prices) == Decimal("80.00")
    big = MarketOrder("o2", "Wholesale", [
        OrderLine("tomato", "I", 300.0),
        OrderLine("apple", "II", 250.0),
    ])
    assert invoice_total(big, prices) == Decimal("831.25")


def test_crates_and_packed_weight():
    assert crates_needed(36.0) == 2
    assert crates_needed(37.0) == 3
    assert packed_weight_kg(36.0) == 39.6


def entries() -> list[HarvestEntry]:
    return [
        HarvestEntry("e1", "north", "tomato", date(2026, 8, 3), 10, 200.0),
        HarvestEntry("e2", "south", "apple", date(2026, 8, 3), 5, 109.0),
        HarvestEntry("e3", "north", "tomato", date(2026, 8, 4), 4, 87.2),
    ]


def test_field_and_crop_summaries():
    assert field_summary(entries()) == {
        "north": {"loads": 2, "crates": 14, "kg": 262.0},
        "south": {"loads": 1, "crates": 5, "kg": 100.0},
    }
    assert crop_summary(entries())["tomato"] == {"loads": 2, "crates": 14, "kg": 262.0}


def test_yield_per_hectare():
    fields = {
        "north": Field("north", "North slope", 0.5, "tomato"),
        "south": Field("south", "Orchard", 0.4, "apple"),
    }
    assert yield_per_hectare(entries(), fields) == {"north": 524.0, "south": 250.0}


def test_daily_log_and_stock_report():
    assert daily_log(entries(), date(2026, 8, 4)) == ["e3 north tomato 4 crates 80.00 kg"]
    stock = lots()
    stock[0].remaining_kg = 0
    assert stock_report(stock, date(2026, 8, 6)) == [
        "L3 tomato II 400.0 kg (7 d)",
        "L1 tomato extra 100.0 kg (5 d)",
    ]
