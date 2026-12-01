from datetime import date

import pytest

from harvest.grading import grade_sample, inspection_sample, meets
from harvest.models import HarvestEntry
from harvest.weights import moisture_adjusted_kg, net_kg, saleable_kg, tare_kg, total_saleable


def load(entry_id: str, crop: str, crates: int, gross: float, moisture=None) -> HarvestEntry:
    return HarvestEntry(entry_id, "north", crop, date(2026, 8, 3), crates, gross, moisture)


def test_tare_of_crates():
    assert tare_kg(10) == 18.0
    with pytest.raises(ValueError):
        tare_kg(-1)


def test_net_weight_takes_off_every_crate():
    assert net_kg(load("e1", "tomato", 10, 200.0)) == 182.0


def test_net_weight_is_never_negative():
    assert net_kg(load("e1", "tomato", 10, 5.0)) == 0.0


def test_grain_at_standard_moisture_keeps_its_weight():
    assert moisture_adjusted_kg("wheat", 1000.0, 14.0) == 1000.0


def test_crop_without_standard_is_unchanged():
    assert moisture_adjusted_kg("tomato", 250.0, 90.0) == 250.0


def test_moisture_out_of_range():
    with pytest.raises(ValueError):
        moisture_adjusted_kg("barley", 100.0, 100.0)


def test_saleable_total_of_fresh_loads():
    loads = [load("e1", "apple", 5, 109.0), load("e2", "apple", 2, 40.6)]
    assert saleable_kg(loads[0]) == 100.0
    assert total_saleable(loads) == 137.0


def test_grade_sample_classes():
    assert grade_sample("tomato", [130.0] * 50, 1) == "extra"
    assert grade_sample("tomato", [130.0] * 50, 2) == "I"
    assert grade_sample("tomato", [100.0] * 20, 0) == "I"
    assert grade_sample("tomato", [70.0] * 20, 2) == "II"
    assert grade_sample("tomato", [50.0] * 10, 0) == "reject"


def test_grade_sample_rejects_bad_input():
    with pytest.raises(ValueError):
        grade_sample("apple", [], 0)
    with pytest.raises(ValueError):
        grade_sample("apple", [150.0], 2)


def test_meets_minimum_grade():
    assert meets("extra", "I")
    assert meets("II", "II")
    assert not meets("II", "I")
    assert not meets("reject", "II")


def test_inspection_sample_is_sorted_and_capped():
    crates = [f"c{i:02d}" for i in range(30)]
    chosen = inspection_sample(crates, 5, seed=7)
    assert len(chosen) == 5
    assert chosen == sorted(chosen)
    assert set(chosen) <= set(crates)
    assert inspection_sample(crates[:3], 5, seed=7) == crates[:3]
