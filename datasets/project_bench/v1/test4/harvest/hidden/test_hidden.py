from datetime import date
from decimal import Decimal

import pytest

from harvest.grading import grade_sample, inspection_sample
from harvest.models import HarvestEntry, Lot, MarketOrder, OrderLine
from harvest.orders import ShortStock, allocate, fill_order, invoice_total
from harvest.pricing import PriceList, line_total
from harvest.weights import moisture_adjusted_kg, net_kg, saleable_kg


def test_B1_wet_grain_is_paid_on_less_weight():
    assert moisture_adjusted_kg("wheat", 1000.0, 20.0) == pytest.approx(930.23, abs=0.01)


def test_B1_dry_grain_is_paid_on_more_weight():
    assert moisture_adjusted_kg("wheat", 1000.0, 11.0) == pytest.approx(1034.88, abs=0.01)


def test_B1_saleable_weight_of_a_wet_barley_load():
    entry = HarvestEntry("e9", "east", "barley", date(2026, 7, 20), 0, 2000.0, 18.0)
    assert saleable_kg(entry) == pytest.approx(1918.13, abs=0.01)


def test_keep_net_weight_never_negative():
    entry = HarvestEntry("e1", "north", "pepper", date(2026, 8, 1), 3, 4.0)
    assert net_kg(entry) == 0.0


def two_lots() -> list[Lot]:
    return [
        Lot("new", "apple", "I", date(2026, 9, 20), 500.0, 0.03, 160.0),
        Lot("old", "apple", "I", date(2026, 9, 10), 200.0, 0.03, 160.0),
    ]


def test_B2_partly_used_lot_is_emptied_not_overdrawn():
    stock = two_lots()
    picks = allocate(OrderLine("apple", "I", 300.0), stock)
    assert [(p.lot_id, p.kg) for p in picks] == [("old", 200.0), ("new", 100.0)]
    assert {lot.lot_id: lot.remaining_kg for lot in stock} == {"new": 400.0, "old": 0.0}


def test_B2_stock_is_conserved_over_an_order():
    stock = two_lots()
    order = MarketOrder("o1", "Market", [OrderLine("apple", "I", 250.0), OrderLine("apple", "II", 300.0)])
    picks = fill_order(order, stock)
    taken = sum(p.kg for line in picks for p in line)
    assert taken == 550.0
    assert sum(lot.remaining_kg for lot in stock) == 150.0
    assert all(lot.remaining_kg >= 0 for lot in stock)


def test_keep_fill_order_restores_stock_when_short():
    stock = two_lots()
    order = MarketOrder("o2", "Market", [OrderLine("apple", "I", 100.0), OrderLine("apple", "extra", 10.0)])
    with pytest.raises(ShortStock):
        fill_order(order, stock)
    assert {lot.lot_id: lot.remaining_kg for lot in stock} == {"new": 500.0, "old": 200.0}


def test_B3_line_total_rounds_halves_up():
    assert line_total(Decimal("0.25"), Decimal("2.5")) == Decimal("0.63")
    assert line_total(Decimal("1.05"), Decimal("0.5")) == Decimal("0.53")


def test_B3_invoice_rounds_lines_halves_up():
    prices = PriceList.in_memory()
    prices.set_price("pepper", "I", Decimal("2.45"))
    order = MarketOrder("o3", "Deli", [OrderLine("pepper", "I", 0.5)])
    assert invoice_total(order, prices) == Decimal("1.23")


def test_keep_line_total_rounds_down_below_half():
    assert line_total(Decimal("0.33"), Decimal("0.4")) == Decimal("0.13")
    assert line_total(Decimal("1.11"), Decimal("0.3")) == Decimal("0.33")


def test_keep_volume_discount_starts_at_500_kg():
    prices = PriceList.in_memory()
    prices.set_price("apple", "I", Decimal("1.00"))
    at_limit = MarketOrder("o4", "Wholesale", [OrderLine("apple", "I", 500.0)])
    below = MarketOrder("o5", "Wholesale", [OrderLine("apple", "I", 499.0)])
    assert invoice_total(at_limit, prices) == Decimal("475.00")
    assert invoice_total(below, prices) == Decimal("499.00")


def sample_prices() -> PriceList:
    prices = PriceList.in_memory()
    prices.set_price("tomato", "I", Decimal("1.90"))
    prices.set_price("apple", "I", Decimal("1.30"))
    prices.set_price("farmer's mix", "II", Decimal("0.80"))
    return prices


def test_S1_crop_search_is_not_injectable():
    prices = sample_prices()
    assert prices.prices_for_crop("x' OR '1'='1") == {}


def test_S1_crop_names_with_quotes_are_found():
    assert sample_prices().prices_for_crop("farmer's mix") == {"II": Decimal("0.80")}


def test_keep_price_board_only_lists_requested_crops():
    prices = sample_prices()
    assert prices.price_board(["apple", "farmer's mix"]) == [
        ("apple", "I", Decimal("1.30")),
        ("farmer's mix", "II", Decimal("0.80")),
    ]
    assert prices.price_board(["x') OR ('1'='1"]) == []


def test_keep_inspection_sample_is_repeatable():
    crates = [f"c{i:03d}" for i in range(200)]
    first = inspection_sample(crates, 12, seed=2026)
    assert first == inspection_sample(crates, 12, seed=2026)
    assert len(set(first)) == 12


def test_keep_grading_thresholds_are_inclusive():
    assert grade_sample("apple", [180.0] * 50, 1) == "extra"
    assert grade_sample("pepper", [120.0] * 20, 1) == "I"
