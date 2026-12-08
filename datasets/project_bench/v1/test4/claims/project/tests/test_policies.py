from datetime import date
from decimal import Decimal

import pytest

from claims.policies import PolicyBook
from conftest import make_policy


def test_cover_includes_both_ends():
    policy = make_policy()
    assert policy.covers(date(2025, 1, 1))
    assert policy.covers(date(2025, 12, 31))
    assert not policy.covers(date(2026, 1, 1))


def test_duplicate_number_rejected(book):
    with pytest.raises(ValueError):
        book.add(make_policy("P-1"))


def test_bad_terms_rejected():
    book = PolicyBook()
    with pytest.raises(ValueError):
        book.add(make_policy(limit=Decimal("0")))
    with pytest.raises(ValueError):
        book.add(make_policy(line="pets"))


def test_cancellation_stops_cover(book):
    book.cancel("P-1", date(2025, 6, 1))
    assert book.in_force("P-1", date(2025, 5, 31))
    assert not book.in_force("P-1", date(2025, 6, 1))


def test_by_holder_sorted(book):
    numbers = [p.number for p in book.by_holder("Nadia Farouk")]
    assert sorted(numbers) == ["P-1", "P-2", "P-3"]
    assert book.by_holder("nobody") == []
