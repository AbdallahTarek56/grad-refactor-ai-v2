from datetime import date
from decimal import Decimal

import pytest

from claims.intake import ClaimIntake
from claims.policies import Policy, PolicyBook


def make_policy(number="P-1", line="home", **overrides):
    values = dict(
        number=number,
        holder="Nadia Farouk",
        line=line,
        start=date(2025, 1, 1),
        end=date(2025, 12, 31),
        limit=Decimal("10000"),
        deductible=Decimal("250"),
        premium=Decimal("600"),
    )
    values.update(overrides)
    return Policy(**values)


@pytest.fixture
def book():
    book = PolicyBook()
    book.add(make_policy("P-1", "home"))
    book.add(make_policy("P-2", "motor", deductible=Decimal("400"), premium=Decimal("900")))
    book.add(make_policy("P-3", "travel", limit=Decimal("3000"), premium=Decimal("80")))
    return book


@pytest.fixture
def desk(book):
    return ClaimIntake(book)
