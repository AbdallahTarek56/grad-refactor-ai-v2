from datetime import date
from decimal import Decimal

import pytest

from coworking.plans import PLANS, HourCredits, first_month_charge, get_plan


def test_first_month_is_prorated():
    assert first_month_charge(PLANS["flex"], date(2025, 4, 16)) == Decimal("75.00")
    assert first_month_charge(PLANS["resident"], date(2025, 4, 1)) == Decimal("320.00")
    assert first_month_charge(PLANS["team"], date(2025, 2, 28)) == Decimal("39.29")


def test_unknown_plan():
    with pytest.raises(KeyError):
        get_plan("gold")


def test_hours_within_a_month():
    credits = HourCredits()
    credits.enrol("m1", PLANS["flex"])
    assert credits.use("m1", date(2025, 5, 6), 1) == 0
    assert credits.remaining("m1", date(2025, 5, 7)) == 1
    assert credits.use("m1", date(2025, 5, 8), 3) == 2
    assert credits.extra_hours("m1") == 2
    assert credits.remaining("m1", date(2025, 5, 9)) == 0


def test_hours_must_be_positive():
    credits = HourCredits()
    with pytest.raises(ValueError):
        credits.use("m1", date(2025, 5, 6), 0)
