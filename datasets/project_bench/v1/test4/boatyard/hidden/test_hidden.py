from datetime import date
from decimal import Decimal

import pytest

from boatyard.documents import DocumentStore, checksum
from boatyard.haulout import HaulOutSchedule, plan_spring_launch
from boatyard.models import Berth, Boat
from boatyard.repairs import PartLine, add_part, billable_hours, open_job
from boatyard.storage import StorageError, StorageYard, berth_fits


def make_boat(boat_id: str, length: float = 9.0, beam: float = 3.0) -> Boat:
    return Boat(boat_id, f"Boat {boat_id}", "O1", length, beam, 5.0)


def test_B1_wide_boat_does_not_fit_a_long_narrow_berth():
    berth = Berth("C01", 12.0, 3.5)
    assert not berth_fits(berth, make_boat("W", 10.0, 4.2))
    yard = StorageYard([berth])
    with pytest.raises(StorageError):
        yard.assign(make_boat("W", 10.0, 4.2))


def test_B2_jobs_opened_without_parts_do_not_share_their_parts():
    first = open_job("J1", "B-1", "Replace anode")
    second = open_job("J2", "B-2", "Polish hull")
    add_part(first, PartLine("AN-3", "Zinc shaft anode", 1, Decimal("12.00")))
    assert second.parts == []
    assert len(first.parts) == 1


def test_B3_labour_is_charged_in_started_quarter_hours():
    assert billable_hours(Decimal("1.1")) == Decimal("1.25")
    assert billable_hours(Decimal("2.01")) == Decimal("2.25")
    assert billable_hours(Decimal("0.3")) == Decimal("0.5")


def test_S1_read_refuses_names_outside_the_boat_folder(tmp_path):
    (tmp_path / "owners.csv").write_text("name,email\n")
    store = DocumentStore(tmp_path / "docs")
    store.save("B-1", "survey.pdf", b"survey")
    with pytest.raises(ValueError):
        store.read("B-1", "../../owners.csv")


def test_keep_read_returns_a_saved_document(tmp_path):
    store = DocumentStore(tmp_path)
    store.save("B-1", "survey.pdf", b"survey")
    assert store.read("B-1", "survey.pdf") == b"survey"


def test_keep_exact_quarter_hours_are_unchanged():
    assert billable_hours(Decimal("1.5")) == Decimal("1.5")
    assert billable_hours(Decimal("3.75")) == Decimal("3.75")


def test_keep_berth_fits_a_boat_that_is_smaller_both_ways():
    assert berth_fits(Berth("C01", 12.0, 4.5), make_boat("N", 11.5, 4.4))
    assert berth_fits(Berth("C02", 10.0, 3.5), make_boat("E", 10.0, 3.5))


def test_keep_open_job_keeps_parts_given():
    part = PartLine("AN-3", "Zinc shaft anode", 1, Decimal("12.00"))
    job = open_job("J3", "B-3", "Replace anode", [part])
    assert job.parts == [part]


def test_keep_release_launched_releases_every_launched_boat():
    berths = [Berth(f"A0{i}", 10.0, 3.5) for i in range(1, 5)]
    yard = StorageYard(berths)
    schedule = HaulOutSchedule()
    boats = [make_boat(f"S{i}") for i in range(1, 5)]
    for boat in boats:
        yard.assign(boat)
    for boat in boats[:3]:
        schedule.book(boat, date(2026, 4, 6), "launch")
    assert yard.release_launched(schedule, date(2026, 4, 6)) == ["A01", "A02", "A03"]
    assert yard.berth_of("S4") == "A04"
    assert yard.occupancy() == pytest.approx(0.25)


def test_keep_duplicates_found_by_content(tmp_path):
    store = DocumentStore(tmp_path)
    store.save("B-1", "a.jpg", b"same")
    store.save("B-1", "b.jpg", b"same")
    assert store.duplicates("B-1") == [["a.jpg", "b.jpg"]]
    assert len(checksum(b"same")) == 32


def test_keep_spring_launch_skips_sunday():
    yard = StorageYard([Berth("A01", 10.0, 3.5), Berth("A02", 10.0, 3.6)])
    boats = [make_boat("P"), make_boat("Q")]
    for boat in boats:
        yard.assign(boat)
    schedule = HaulOutSchedule(max_per_day=1)
    planned = plan_spring_launch(schedule, yard, boats, date(2026, 4, 11), date(2026, 4, 20))
    assert [p.day for p in planned] == [date(2026, 4, 11), date(2026, 4, 13)]
