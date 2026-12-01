from datetime import date
from decimal import Decimal

import pytest

from subject import (
    SavingsGoal,
    months_between,
    months_to_reach,
    project_balance,
    required_deposit,
)


def D(text):
    return Decimal(text)


def make_goal():
    return SavingsGoal(" Car ", D("10000"), date(2027, 1, 1))


def test_months_between():
    assert months_between(date(2026, 1, 15), date(2026, 3, 15)) == 2
    assert months_between(date(2026, 1, 15), date(2026, 3, 14)) == 1
    assert months_between(date(2026, 1, 31), date(2026, 2, 28)) == 0
    assert months_between(date(2025, 11, 1), date(2026, 2, 1)) == 3
    assert months_between(date(2026, 1, 1), date(2026, 1, 1)) == 0


def test_months_between_reversed():
    with pytest.raises(ValueError):
        months_between(date(2026, 3, 1), date(2026, 2, 1))


def test_project_balance_with_interest():
    assert project_balance(D("1000"), D("100"), D("12"), 3) == [D("1111.00"), D("1223.11"), D("1336.34")]


def test_project_balance_no_interest_and_zero_months():
    assert project_balance(D("0"), D("100"), D("0"), 3) == [D("100"), D("200"), D("300")]
    assert project_balance(D("50"), D("100"), D("12"), 0) == []


def test_project_balance_errors():
    with pytest.raises(ValueError):
        project_balance(D("0"), D("100"), D("0"), -1)
    with pytest.raises(ValueError):
        project_balance(D("0"), D("-1"), D("0"), 3)
    with pytest.raises(ValueError):
        project_balance(D("0"), D("1"), D("-1"), 3)


def test_months_to_reach_boundaries():
    assert months_to_reach(D("300"), D("0"), D("100"), D("0")) == 3
    assert months_to_reach(D("300.01"), D("0"), D("100"), D("0")) == 4
    assert months_to_reach(D("1336.34"), D("1000"), D("100"), D("12")) == 3
    assert months_to_reach(D("1336.35"), D("1000"), D("100"), D("12")) == 4


def test_months_to_reach_already_there_or_never():
    assert months_to_reach(D("500"), D("500"), D("0"), D("0")) == 0
    assert months_to_reach(D("500"), D("600"), D("0"), D("0")) == 0
    assert months_to_reach(D("500"), D("100"), D("0"), D("0")) is None


def test_months_to_reach_max_months_inclusive():
    assert months_to_reach(D("1000"), D("0"), D("100"), D("0"), max_months=9) is None
    assert months_to_reach(D("1000"), D("0"), D("100"), D("0"), max_months=10) == 10


def test_required_deposit_without_interest():
    assert required_deposit(D("1200"), D("0"), 12, D("0")) == D("100.00")
    assert required_deposit(D("1000"), D("0"), 12, D("0")) == D("83.34")
    assert required_deposit(D("1000"), D("400"), 6, D("0")) == D("100.00")


def test_required_deposit_with_interest_is_minimal():
    assert required_deposit(D("1336.34"), D("1000"), 3, D("12")) == D("100.00")
    assert required_deposit(D("1336.35"), D("1000"), 3, D("12")) == D("100.01")
    assert required_deposit(D("1100"), D("1000"), 1, D("12")) == D("89.11")
    assert required_deposit(D("10000"), D("0"), 24, D("6")) == D("391.25")


def test_required_deposit_edges():
    assert required_deposit(D("500"), D("2000"), 12, D("5")) == D("0.00")
    assert required_deposit(D("500"), D("500"), 12, D("5")) == D("0.00")
    with pytest.raises(ValueError):
        required_deposit(D("500"), D("0"), 0, D("5"))


def test_goal_constructor():
    goal = make_goal()
    assert goal.name == "Car"
    assert goal.balance() == D("0")
    with pytest.raises(ValueError):
        SavingsGoal("x", D("0"), date(2027, 1, 1))


def test_deposit_and_withdraw():
    goal = make_goal()
    assert goal.deposit(date(2026, 1, 5), D("2500")) == D("2500")
    assert goal.withdraw(date(2026, 2, 5), D("500")) == D("2000")
    assert goal.movements == [(date(2026, 1, 5), D("2500")), (date(2026, 2, 5), D("-500"))]


def test_deposit_withdraw_errors():
    goal = make_goal()
    goal.deposit(date(2026, 1, 5), D("100"))
    with pytest.raises(ValueError):
        goal.deposit(date(2026, 1, 6), D("0"))
    with pytest.raises(ValueError):
        goal.withdraw(date(2026, 1, 6), D("100.01"))
    with pytest.raises(ValueError):
        goal.withdraw(date(2026, 1, 6), D("0"))
    assert goal.withdraw(date(2026, 1, 6), D("100")) == D("0")
    assert len(goal.movements) == 2


def test_progress_and_milestones():
    goal = make_goal()
    assert goal.progress_percent() == 0
    assert goal.milestones_reached() == []
    goal.deposit(date(2026, 1, 5), D("2499.99"))
    assert goal.progress_percent() == 24
    assert goal.milestones_reached() == []
    goal.deposit(date(2026, 1, 6), D("0.01"))
    assert goal.progress_percent() == 25
    assert goal.milestones_reached() == [25]
    goal.deposit(date(2026, 1, 7), D("5000"))
    assert goal.milestones_reached() == [25, 50, 75]


def test_progress_capped():
    goal = make_goal()
    goal.deposit(date(2026, 1, 5), D("12000"))
    assert goal.progress_percent() == 100
    assert goal.milestones_reached() == [25, 50, 75, 100]


def test_on_track_boundary():
    goal = make_goal()
    goal.deposit(date(2026, 1, 1), D("2500"))
    assert goal.on_track(date(2026, 1, 1), D("500")) is False
    assert goal.on_track(date(2026, 1, 1), D("625")) is True
    assert goal.on_track(date(2026, 1, 2), D("625")) is False


def test_on_track_after_deadline():
    goal = make_goal()
    goal.deposit(date(2026, 1, 1), D("9999.99"))
    assert goal.on_track(date(2027, 2, 1), D("1000")) is False
    goal.deposit(date(2026, 1, 2), D("0.01"))
    assert goal.on_track(date(2027, 2, 1), D("0")) is True


def test_goals_do_not_share_movements():
    a = make_goal()
    b = make_goal()
    a.deposit(date(2026, 1, 1), D("1"))
    assert b.movements == []
