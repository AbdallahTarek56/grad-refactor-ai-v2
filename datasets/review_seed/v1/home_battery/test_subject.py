import pytest

from subject import Battery, cheapest_hours, plan_by_price, plan_cheapest, simulate_cost


def test_battery_validation():
    with pytest.raises(ValueError):
        Battery(0, 3, 4)
    with pytest.raises(ValueError):
        Battery(10, 3, 4, stored_kwh=10.5)
    assert Battery(10, 3, 4, stored_kwh=10).soc_pct == 100.0


def test_soc_and_usable():
    b = Battery(10, 3, 4, stored_kwh=2.5)
    assert b.soc_pct == 25.0
    assert b.usable_kwh == 1.5
    assert Battery(10, 3, 4, stored_kwh=1.0).usable_kwh == 0.0
    assert Battery(10, 3, 4, stored_kwh=0.5).usable_kwh == 0.0


def test_charge_capped_by_rate_and_efficiency():
    b = Battery(10, 3, 4)
    assert b.charge(5, 1) == 3.0
    assert b.stored_kwh == pytest.approx(2.7)
    assert b.soc_pct == 27.0


def test_charge_below_rate_and_half_hour():
    b = Battery(10, 3, 4, charge_efficiency=0.5)
    assert b.charge(2, 0.5) == 1.0
    assert b.stored_kwh == 0.5


def test_charge_stops_at_capacity():
    b = Battery(10, 3, 4, stored_kwh=2.7)
    assert b.charge(3, 4) == 8.111
    assert b.stored_kwh == pytest.approx(10.0)
    assert b.charge(3, 1) == 0.0


def test_charge_negative_raises():
    b = Battery(10, 3, 4)
    with pytest.raises(ValueError):
        b.charge(-1, 1)
    with pytest.raises(ValueError):
        b.charge(1, -1)
    assert b.stored_kwh == 0.0


def test_discharge_capped_by_rate_and_min_soc():
    b = Battery(10, 3, 4, stored_kwh=10)
    assert b.discharge(10, 1) == 4.0
    assert b.stored_kwh == 6.0
    assert b.discharge(4, 2) == 5.0
    assert b.stored_kwh == 1.0
    assert b.discharge(4, 1) == 0.0
    assert b.discharged_total_kwh == 9.0


def test_discharge_below_rate_and_negative():
    b = Battery(10, 3, 4, stored_kwh=10, min_soc_pct=0)
    assert b.discharge(1.5, 2) == 3.0
    assert b.stored_kwh == 7.0
    with pytest.raises(ValueError):
        b.discharge(1, -2)


def test_equivalent_cycles():
    b = Battery(10, 3, 4, stored_kwh=10)
    b.discharge(4, 1)
    b.discharge(4, 1)
    assert b.equivalent_cycles() == 0.8


def test_plan_by_price_inclusive_thresholds():
    prices = [0.10, 0.20, 0.30, 0.15, 0.40, 0.29]
    assert plan_by_price(prices, 0.15, 0.30) == [
        "charge",
        "idle",
        "discharge",
        "charge",
        "discharge",
        "idle",
    ]
    assert plan_by_price([], 0.1, 0.2) == []


def test_plan_by_price_threshold_order():
    with pytest.raises(ValueError):
        plan_by_price([0.1], 0.3, 0.3)
    with pytest.raises(ValueError):
        plan_by_price([0.1], 0.3, 0.15)


def test_cheapest_hours():
    prices = [0.3, 0.1, 0.2, 0.1, 0.5]
    assert cheapest_hours(prices, 2) == [1, 3]
    assert cheapest_hours(prices, 3) == [1, 2, 3]
    assert cheapest_hours(prices, 10) == [0, 1, 2, 3, 4]


def test_cheapest_hours_ties_and_zero():
    assert cheapest_hours([0.2, 0.1, 0.1, 0.1], 2) == [1, 2]
    assert cheapest_hours([0.2, 0.1], 0) == []
    assert cheapest_hours([0.2, 0.1], -1) == []


def test_plan_cheapest():
    prices = [0.3, 0.1, 0.2, 0.1, 0.5]
    assert plan_cheapest(prices, 2, 2) == ["discharge", "charge", "idle", "charge", "discharge"]
    assert plan_cheapest(prices, 0, 1) == ["idle", "idle", "idle", "idle", "discharge"]


def test_plan_cheapest_tie_prefers_later_and_no_overlap():
    assert plan_cheapest([0.5, 0.1, 0.5], 1, 1) == ["idle", "charge", "discharge"]
    assert plan_cheapest([0.1, 0.2], 2, 1) == ["charge", "charge"]


def test_simulate_cost_with_battery():
    b = Battery(10, 3, 4, charge_efficiency=1.0, min_soc_pct=0)
    prices = [0.1, 0.1, 0.5, 0.5]
    actions = ["charge", "charge", "discharge", "discharge"]
    assert simulate_cost(b, prices, actions, [1, 1, 2, 5]) == 1.3
    assert b.stored_kwh == 0.0
    assert b.discharged_total_kwh == 6.0


def test_simulate_cost_idle_buys_load():
    b = Battery(10, 3, 4)
    assert simulate_cost(b, [0.1, 0.1, 0.5, 0.5], ["idle"] * 4, [1, 1, 2, 5]) == 3.7
    assert b.stored_kwh == 0.0


def test_simulate_cost_errors():
    b = Battery(10, 3, 4)
    with pytest.raises(ValueError):
        simulate_cost(b, [0.1, 0.2], ["idle"], [1, 1])
    with pytest.raises(ValueError):
        simulate_cost(b, [0.1], ["sell"], [1])


def test_batteries_do_not_share_state():
    a = Battery(10, 3, 4)
    b = Battery(10, 3, 4)
    a.charge(3, 1)
    assert b.stored_kwh == 0.0
