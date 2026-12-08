from datetime import date

import pytest

from subject import Household, Pet, add_months, age_in_weeks

BIRTH = date(2026, 1, 1)


def rex():
    return Pet("Rex", " Dog ", BIRTH)


def home():
    h = Household()
    h.add(rex())
    h.add(Pet("Tom", "cat", date(2026, 1, 15)))
    return h


def test_add_months_clamps_month_end():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)


def test_add_months_year_rollover():
    assert add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)
    assert add_months(date(2026, 12, 10), 12) == date(2027, 12, 10)
    assert add_months(date(2026, 8, 31), 36) == date(2029, 8, 31)
    assert add_months(date(2026, 5, 5), 0) == date(2026, 5, 5)


def test_age_in_weeks():
    assert age_in_weeks(BIRTH, date(2026, 1, 14)) == 1
    assert age_in_weeks(BIRTH, date(2026, 1, 15)) == 2
    assert age_in_weeks(BIRTH, BIRTH) == 0
    with pytest.raises(ValueError):
        age_in_weeks(BIRTH, date(2025, 12, 31))


def test_pet_species_normalized_and_checked():
    assert rex().species == "dog"
    with pytest.raises(ValueError):
        Pet("Polly", "parrot", BIRTH)


def test_due_date_first_dose_by_age():
    pet = rex()
    assert pet.due_date("dhpp") == date(2026, 2, 26)
    assert pet.due_date("Rabies") == date(2026, 3, 26)


def test_record_dose_counts_and_booster():
    pet = rex()
    assert pet.record_dose("DHPP", date(2026, 2, 26)) == 1
    assert pet.due_date("dhpp") == date(2027, 2, 26)
    assert pet.record_dose("dhpp", date(2026, 3, 30)) == 2
    assert pet.due_date("dhpp") == date(2027, 3, 30)


def test_record_dose_keeps_date_order():
    pet = rex()
    pet.record_dose("rabies", date(2026, 6, 1))
    pet.record_dose("rabies", date(2026, 4, 1))
    assert pet.doses["rabies"] == [date(2026, 4, 1), date(2026, 6, 1)]
    assert pet.due_date("rabies") == date(2029, 6, 1)


def test_record_dose_errors():
    pet = rex()
    pet.record_dose("rabies", date(2026, 4, 1))
    with pytest.raises(ValueError):
        pet.record_dose("rabies", date(2026, 4, 1))
    with pytest.raises(ValueError):
        pet.record_dose("rabies", date(2025, 12, 31))
    with pytest.raises(ValueError):
        pet.record_dose("fvrcp", date(2026, 4, 1))
    assert pet.doses == {"rabies": [date(2026, 4, 1)]}


def test_record_dose_on_birth_day_allowed():
    pet = rex()
    assert pet.record_dose("dhpp", BIRTH) == 1


def test_status_due_boundaries():
    pet = rex()
    assert pet.status("dhpp", date(2026, 2, 26)) == "due soon"
    assert pet.status("dhpp", date(2026, 2, 27)) == "overdue"
    assert pet.status("dhpp", date(2026, 1, 27)) == "due soon"
    assert pet.status("dhpp", date(2026, 1, 26)) == "ok"


def test_status_custom_window():
    pet = rex()
    assert pet.status("dhpp", date(2026, 2, 25), soon_days=0) == "ok"
    assert pet.status("dhpp", date(2026, 2, 26), soon_days=0) == "due soon"
    assert pet.status("dhpp", date(2026, 2, 16), soon_days=10) == "due soon"


def test_cat_schedule():
    cat = Pet("Tom", "cat", date(2026, 1, 15))
    assert cat.due_date("fvrcp") == date(2026, 3, 12)
    cat.record_dose("rabies", date(2026, 4, 9))
    assert cat.due_date("rabies") == date(2027, 4, 9)


def test_household_duplicate_name():
    h = home()
    with pytest.raises(ValueError):
        h.add(Pet("REX", "cat", BIRTH))
    assert sorted(h.pets) == ["rex", "tom"]


def test_reminders_window_inclusive():
    h = home()
    assert h.reminders(date(2026, 2, 20)) == [
        (date(2026, 2, 26), "Rex", "dhpp"),
        (date(2026, 3, 12), "Tom", "fvrcp"),
    ]
    assert h.reminders(date(2026, 2, 20), within_days=34)[2:] == [
        (date(2026, 3, 26), "Rex", "leptospirosis"),
        (date(2026, 3, 26), "Rex", "rabies"),
    ]
    assert len(h.reminders(date(2026, 2, 20), within_days=33)) == 2


def test_reminders_include_overdue_and_sort_by_pet():
    h = home()
    h.add(Pet("Ace", "dog", BIRTH))
    got = h.reminders(date(2026, 3, 1), within_days=0)
    assert got == [(date(2026, 2, 26), "Ace", "dhpp"), (date(2026, 2, 26), "Rex", "dhpp")]


def test_reminders_drop_after_dose():
    h = home()
    h.pets["rex"].record_dose("dhpp", date(2026, 2, 26))
    assert h.reminders(date(2026, 2, 20)) == [(date(2026, 3, 12), "Tom", "fvrcp")]


def test_overdue_count():
    h = home()
    assert h.overdue_count(date(2026, 3, 26)) == 2
    assert h.overdue_count(date(2026, 3, 27)) == 4
    assert h.overdue_count(date(2026, 1, 1)) == 0


def test_households_and_pets_do_not_share_state():
    a, b = rex(), rex()
    a.record_dose("dhpp", date(2026, 2, 26))
    assert b.doses == {}
    assert Household().pets == {}
