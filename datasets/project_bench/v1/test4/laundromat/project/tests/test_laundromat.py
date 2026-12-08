from datetime import date, datetime

import pytest

from laundromat.cards import CardError, CardRegistry, top_up_bonus
from laundromat.machines import Fleet, Machine, MachineKind, MachineState
from laundromat.maintenance import MaintenanceLog, machines_due_for_service
from laundromat.pricing import dryer_price, wash_price
from laundromat.takings import Till, machine_kind_report, store_report

NOON = datetime(2026, 3, 2, 12, 0)
MORNING = datetime(2026, 3, 2, 8, 30)


def make_fleet() -> Fleet:
    fleet = Fleet()
    fleet.add(Machine("W1", "centre", MachineKind.WASHER, 8))
    fleet.add(Machine("W2", "centre", MachineKind.WASHER, 14))
    fleet.add(Machine("D1", "centre", MachineKind.DRYER, 10))
    fleet.add(Machine("W9", "harbour", MachineKind.WASHER, 8))
    return fleet


def test_wash_prices():
    assert wash_price("normal", 8, NOON) == 450
    assert wash_price("hot", 14, NOON) == 700
    assert wash_price("normal", 8, MORNING) == 360


def test_dryer_price_whole_blocks():
    assert dryer_price(30, NOON) == 300
    with pytest.raises(ValueError):
        dryer_price(0, NOON)


def test_top_up_with_bonus_and_payment():
    cards = CardRegistry()
    cards.issue("C1", "Ana")
    assert cards.top_up("C1", 6000) == 6600
    card = cards.pay("C1", 450)
    assert card.balance == 6150
    assert card.points == 4
    assert top_up_bonus(1000) == 0


def test_blocked_card_cannot_pay():
    cards = CardRegistry()
    cards.issue("C1", "Ana")
    cards.top_up("C1", 1000)
    cards.block("C1")
    with pytest.raises(CardError):
        cards.pay("C1", 350)


def test_available_machines_smallest_first():
    fleet = make_fleet()
    found = fleet.available("centre", MachineKind.WASHER)
    assert [m.machine_id for m in found] == ["W1", "W2"]
    assert [m.machine_id for m in fleet.available("centre", MachineKind.WASHER, 10)] == ["W2"]


def test_three_faults_take_machine_out_of_service(tmp_path):
    fleet = make_fleet()
    log = MaintenanceLog(tmp_path)
    machine = fleet.get("W1")
    for _ in range(3):
        machine.report_fault(log, "door does not lock")
    assert machine.state is MachineState.OUT_OF_SERVICE
    log.return_to_service(machine, "new door lock", cost=4200)
    assert machine.state is MachineState.IDLE
    assert len(log.entries_for("W1")) == 4


def test_photo_and_service(tmp_path):
    log = MaintenanceLog(tmp_path)
    saved = log.attach_photo("W1", "door.jpg", b"jpeg")
    assert saved.read_bytes() == b"jpeg"
    machine = Machine("W1", "centre", MachineKind.WASHER, 8, cycles_since_service=520)
    assert machines_due_for_service([machine]) == ["W1"]
    log.record_service(machine, "belts and filters", cost=1500)
    assert machine.cycles_since_service == 0
    today = date.today()
    assert log.costs_by_machine(today, today) == {"W1": 1500}


def test_day_of_sales():
    fleet = make_fleet()
    cards = CardRegistry()
    cards.issue("C1", "Ana")
    cards.top_up("C1", 1000)
    till = Till(fleet, cards, date(2026, 3, 2))
    till.sell_wash("W1", "normal", NOON, card_id="C1")
    sale = till.sell_drying("D1", 40, NOON)
    till.sell_wash("W9", "quick", NOON)
    till.refund(sale)
    assert store_report(till.sales)[0].startswith("centre")
    assert len(machine_kind_report(till.sales)) == 2
    summary = till.close_day(date(2026, 3, 3))
    assert (summary.cycles, summary.card_total, summary.coin_total) == (3, 450, 750)
    assert summary.net == 800
    assert till.sales == []
