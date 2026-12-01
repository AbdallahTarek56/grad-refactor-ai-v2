import pytest

from subject import Bed, conflicts, crop_key, grid_count, plants_along, seeds_needed


def test_crop_key():
    assert crop_key("  Tomato ") == "tomato"
    with pytest.raises(ValueError):
        crop_key("okra")


def test_plants_along_includes_both_ends():
    assert plants_along(100, 25) == 5
    assert plants_along(99, 25) == 4
    assert plants_along(10, 25) == 1
    assert plants_along(0.3, 0.1) == 4


def test_plants_along_edges():
    assert plants_along(100, 25, 5) == 4
    assert plants_along(10, 25, 5) == 1
    assert plants_along(10, 25, 6) == 0


def test_plants_along_bad_spacing():
    with pytest.raises(ValueError):
        plants_along(100, 0)
    with pytest.raises(ValueError):
        plants_along(100, -5)


def test_grid_count_uses_both_spacings():
    assert grid_count("lettuce", 120, 100) == 16
    assert grid_count("carrot", 120, 100) == 114
    assert grid_count("tomato", 120, 100) == 4


def test_grid_count_orientation_and_edge():
    assert grid_count("lettuce", 100, 120) == 20
    assert grid_count("lettuce", 120, 100, edge_cm=0) == 25
    with pytest.raises(ValueError):
        grid_count("okra", 100, 100)


def test_seeds_needed_rounds_up():
    assert seeds_needed(16, 80) == 20
    assert seeds_needed(114, 70) == 163
    assert seeds_needed(10, 100) == 10
    assert seeds_needed(10, 100, seeds_per_spot=3) == 30


def test_seeds_needed_germination_limits():
    for pct in (0, -5, 100.1):
        with pytest.raises(ValueError):
            seeds_needed(10, pct)
    assert seeds_needed(0, 50) == 0


def test_conflicts():
    assert conflicts(["Bean", "onion", "tomato"]) == [("bean", "onion")]
    assert conflicts(["potato", "bean", "tomato", "onion"]) == [("bean", "onion"), ("potato", "tomato")]
    assert conflicts(["carrot", "lettuce"]) == []
    assert conflicts([]) == []


def test_conflicts_unknown_crop():
    with pytest.raises(ValueError):
        conflicts(["bean", "okra"])


def test_bed_area_and_remaining():
    bed = Bed("North", 120, 300)
    assert bed.area_m2 == 3.6
    assert bed.remaining_cm == 300


def test_add_section_returns_remaining_and_exact_fit():
    bed = Bed("North", 120, 300)
    assert bed.add_section("Lettuce", 100) == 200
    assert bed.add_section("carrot", 150) == 50
    assert bed.add_section("tomato", 50) == 0
    assert bed.sections == [("lettuce", 100), ("carrot", 150), ("tomato", 50)]


def test_add_section_too_long_or_empty():
    bed = Bed("North", 120, 300)
    bed.add_section("lettuce", 250)
    for length in (51, 0, -10):
        with pytest.raises(ValueError):
            bed.add_section("carrot", length)
    assert bed.sections == [("lettuce", 250)]


def test_add_section_bad_neighbour_only_adjacent():
    bed = Bed("South", 120, 300)
    bed.add_section("bean", 100)
    with pytest.raises(ValueError):
        bed.add_section("onion", 50)
    bed.add_section("carrot", 50)
    assert bed.add_section("onion", 50) == 100


def test_add_section_conflict_is_symmetric():
    bed = Bed("South", 120, 300)
    bed.add_section("potato", 100)
    with pytest.raises(ValueError):
        bed.add_section("Tomato", 50)
    assert bed.remaining_cm == 200


def test_plant_counts():
    bed = Bed("North", 120, 300)
    bed.add_section("lettuce", 100)
    bed.add_section("carrot", 150)
    bed.add_section("tomato", 50)
    assert bed.plant_counts() == {"lettuce": 16, "carrot": 174, "tomato": 2}


def test_plant_counts_sums_repeated_crop():
    bed = Bed("East", 120, 300)
    bed.add_section("lettuce", 100)
    bed.add_section("carrot", 100)
    bed.add_section("lettuce", 100)
    assert bed.plant_counts() == {"lettuce": 32, "carrot": 114}
    assert bed.plant_counts(edge_cm=0) == {"lettuce": 50, "carrot": 147}
    assert Bed("Empty", 100, 100).plant_counts() == {}


def test_beds_do_not_share_sections():
    a, b = Bed("A", 100, 100), Bed("B", 100, 100)
    a.add_section("carrot", 50)
    assert b.sections == []
