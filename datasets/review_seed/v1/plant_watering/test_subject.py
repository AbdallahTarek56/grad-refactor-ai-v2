from datetime import date

import pytest

from subject import Plant, PlantCare, season_of, watering_interval

APR1 = date(2026, 4, 1)


def apr(day):
    return date(2026, 4, day)


def care():
    c = PlantCare()
    c.add(Plant("Monty", "pothos", last_watered=APR1))
    c.add(Plant("Fred", "fern", last_watered=apr(5)))
    c.add(Plant("Cleo", "cactus"))
    c.add(Plant("Sid", "succulent", last_watered=APR1))
    return c


def test_season_boundaries():
    assert season_of(date(2026, 12, 1)) == "winter"
    assert season_of(date(2026, 2, 28)) == "winter"
    assert season_of(date(2026, 3, 1)) == "spring"
    assert season_of(date(2026, 5, 31)) == "spring"
    assert season_of(date(2026, 6, 1)) == "summer"
    assert season_of(date(2026, 8, 31)) == "summer"
    assert season_of(date(2026, 9, 1)) == "autumn"
    assert season_of(date(2026, 11, 30)) == "autumn"


def test_interval_season_factor_rounds_half_up():
    assert watering_interval("pothos", APR1) == 7
    assert watering_interval("pothos", date(2026, 1, 5)) == 11
    assert watering_interval("pothos", date(2026, 7, 5)) == 5
    assert watering_interval("fern", date(2026, 1, 5)) == 5
    assert watering_interval("cactus", date(2026, 7, 5)) == 16


def test_interval_pot_size_limits():
    assert watering_interval("pothos", APR1, 10) == 8
    assert watering_interval("pothos", APR1, 9.99) == 7
    assert watering_interval("pothos", APR1, 1.0) == 7
    assert watering_interval("pothos", APR1, 0.99) == 6


def test_interval_never_below_one():
    assert watering_interval("seedling", date(2026, 7, 5), 0.5) == 1
    assert watering_interval("fern", date(2026, 7, 5), 0.5) == 1


def test_interval_species_name():
    assert watering_interval("  FICUS ", APR1) == 6
    with pytest.raises(ValueError):
        watering_interval("oak", APR1)


def test_add_duplicate_and_unknown_species():
    c = care()
    with pytest.raises(ValueError):
        c.add(Plant("monty", "fern"))
    with pytest.raises(ValueError):
        c.add(Plant("Oakley", "oak"))
    assert sorted(c.plants) == ["cleo", "fred", "monty", "sid"]


def test_get_is_case_insensitive():
    c = care()
    assert c.get("MONTY").species == "pothos"
    with pytest.raises(KeyError):
        c.get("nobody")


def test_water_updates_and_returns_next_due():
    c = care()
    assert c.water("cleo", APR1) == apr(22)
    assert c.get("Cleo").last_watered == APR1
    assert c.water("cleo", APR1) == apr(22)


def test_water_rejects_earlier_date():
    c = care()
    with pytest.raises(ValueError):
        c.water("Fred", apr(4))
    assert c.get("Fred").last_watered == apr(5)


def test_next_due_uses_season_of_last_watering():
    c = PlantCare()
    c.add(Plant("Monty", "pothos", last_watered=date(2026, 2, 26)))
    assert c.next_due("monty") == date(2026, 3, 9)
    assert care().next_due("Cleo") is None


def test_overdue_days():
    c = care()
    assert c.overdue_days("Monty", apr(8)) == 0
    assert c.overdue_days("Monty", apr(10)) == 2
    assert c.overdue_days("Monty", apr(5)) == 0
    assert c.overdue_days("Cleo", apr(30)) == 0


def test_due_today_order():
    c = care()
    assert c.due_today(apr(7)) == ["Cleo"]
    assert c.due_today(apr(8)) == ["Cleo", "Fred", "Monty"]
    c.water("Cleo", apr(9))
    assert c.due_today(apr(11)) == ["Fred", "Monty"]


def test_due_today_more_overdue_first():
    c = care()
    c.water("Cleo", apr(1))
    c.add(Plant("Aloe", "succulent", last_watered=apr(2)))
    assert c.due_today(apr(16)) == ["Fred", "Monty", "Sid", "Aloe"]
    c.water("Fred", apr(15))
    assert c.due_today(apr(16)) == ["Monty", "Sid", "Aloe"]


def test_snooze_limits():
    c = care()
    assert c.snooze("Fred", apr(10), 7) == apr(17)
    assert c.snooze("Fred", apr(10)) == apr(11)
    for days in (0, 8):
        with pytest.raises(ValueError):
            c.snooze("Fred", apr(10), days)


def test_snooze_hides_until_date():
    c = care()
    c.snooze("Fred", apr(10), 2)
    assert c.due_today(apr(11)) == ["Cleo", "Monty"]
    assert c.due_today(apr(12)) == ["Cleo", "Fred", "Monty"]


def test_water_clears_snooze():
    c = care()
    c.snooze("Fred", apr(10), 5)
    c.water("Fred", apr(10))
    assert c.get("Fred").snoozed_until is None
    assert c.due_today(apr(13)) == ["Cleo", "Monty", "Fred"]


def test_empty_care():
    assert PlantCare().due_today(APR1) == []


def test_instances_do_not_share_plants():
    a, b = PlantCare(), PlantCare()
    a.add(Plant("Monty", "pothos"))
    assert b.plants == {}
