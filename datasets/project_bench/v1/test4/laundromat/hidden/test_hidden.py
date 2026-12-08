import logging
from datetime import date, datetime

import pytest

from laundromat.cards import CardError, CardRegistry, top_up_bonus
from laundromat.machines import Fleet, Machine, MachineKind, MachineState
from laundromat.maintenance import MaintenanceLog, machines_due_for_service
from laundromat.pricing import dryer_price
from laundromat.takings import Till

NOON = datetime(2026, 3, 2, 12, 0)
MORNING = datetime(2026, 3, 2, 7, 0)


def test_B1_top_up_of_exactly_the_threshold_earns_the_bonus():
    assert top_up_bonus(2000) == 100
    assert top_up_bonus(5000) == 500


def test_keep_top_up_below_threshold_has_no_bonus():
    assert top_up_bonus(1999) == 0
    assert top_up_bonus(4999) == 249
    assert top_up_bonus(7000) == 700


def test_B2_dryer_charges_every_started_block():
    assert dryer_price(11, NOON) == 200
    assert dryer_price(25, NOON) == 300
    assert dryer_price(5, NOON) == 100
    assert dryer_price(11, MORNING) == 160


def test_keep_dryer_whole_blocks():
    assert dryer_price(1, NOON) == 100
    assert dryer_price(20, NOON) == 200
    assert dryer_price(90, NOON) == 900
    with pytest.raises(ValueError):
        dryer_price(91, NOON)


def test_B3_running_machine_is_due_on_a_later_call():
    machine = Machine("W1", "centre", MachineKind.WASHER, 8, cycles_since_service=499)
    machine.start()
    assert machines_due_for_service([machine]) == []
    machine.finish()
    assert machines_due_for_service([machine]) == ["W1"]


def test_keep_explicit_skip_list_is_respected():
    first = Machine("W1", "centre", MachineKind.WASHER, 8, cycles_since_service=600)
    second = Machine("W2", "centre", MachineKind.WASHER, 8, cycles_since_service=700)
    third = Machine("W3", "centre", MachineKind.WASHER, 8, cycles_since_service=10)
    assert machines_due_for_service([first, second, third], ["W2"]) == ["W1"]


def test_S1_photo_name_cannot_leave_the_machine_folder(tmp_path):
    attachments = tmp_path / "attachments"
    log = MaintenanceLog(attachments)
    with pytest.raises(ValueError):
        log.attach_photo("W1", "../../escape.jpg", b"x")
    with pytest.raises(ValueError):
        log.attach_photo("W1", "../W2/door.jpg", b"x")
    assert not (tmp_path / "escape.jpg").exists()
    assert not (attachments / "W2" / "door.jpg").exists()


def test_keep_plain_photo_name_is_saved(tmp_path):
    log = MaintenanceLog(tmp_path)
    saved = log.attach_photo("W1", "drum.PNG", b"png")
    assert saved == tmp_path / "W1" / "drum.PNG"
    assert saved.read_bytes() == b"png"
    with pytest.raises(ValueError):
        log.attach_photo("W1", "notes.txt", b"text")


def test_keep_retire_store_removes_every_machine_of_that_store():
    fleet = Fleet()
    for number in range(1, 6):
        fleet.add(Machine(f"W{number}", "harbour", MachineKind.WASHER, 8))
    fleet.add(Machine("D1", "centre", MachineKind.DRYER, 10))
    removed = fleet.retire_store("harbour")
    assert sorted(m.machine_id for m in removed) == ["W1", "W2", "W3", "W4", "W5"]
    assert [m.machine_id for m in fleet.all()] == ["D1"]


def test_keep_refused_card_is_logged_and_raised(caplog):
    fleet = Fleet()
    fleet.add(Machine("W1", "centre", MachineKind.WASHER, 8))
    cards = CardRegistry()
    cards.issue("C1", "Ana")
    till = Till(fleet, cards, date(2026, 3, 2))
    with caplog.at_level(logging.ERROR, logger="laundromat.takings"):
        with pytest.raises(CardError):
            till.sell_wash("W1", "normal", NOON, card_id="C1")
    assert "C1" in caplog.text
    assert fleet.get("W1").state is MachineState.IDLE
    assert till.sales == []


def test_keep_close_day_starts_empty():
    fleet = Fleet()
    fleet.add(Machine("W1", "centre", MachineKind.WASHER, 8))
    till = Till(fleet, CardRegistry(), date(2026, 3, 2))
    till.sell_wash("W1", "duvet", NOON)
    first = till.close_day(date(2026, 3, 3))
    assert (first.cycles, first.coin_total) == (1, 900)
    fleet.get("W1").finish()
    till.sell_wash("W1", "quick", NOON)
    second = till.close_day(date(2026, 3, 4))
    assert (second.day, second.cycles, second.coin_total) == (date(2026, 3, 3), 1, 350)
