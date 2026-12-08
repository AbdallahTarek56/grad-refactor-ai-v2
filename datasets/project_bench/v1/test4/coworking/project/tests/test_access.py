from datetime import date, datetime

import pytest

from coworking.access import CODE_LENGTH
from coworking.members import Member


def test_pass_opens_the_door_in_opening_hours(office):
    access_pass = office.issue("m1", date(2025, 5, 1), date(2025, 5, 31))
    assert len(access_pass.code) == CODE_LENGTH
    assert office.admits(access_pass.code, datetime(2025, 5, 12, 9, 15))
    assert not office.admits(access_pass.code, datetime(2025, 6, 1, 9, 15))
    assert not office.admits("NOPE", datetime(2025, 5, 12, 9, 15))


def test_night_access_depends_on_plan(office):
    flex = office.issue("m1", date(2025, 5, 1), date(2025, 5, 31))
    resident = office.issue("m2", date(2025, 5, 1), date(2025, 5, 31))
    assert not office.admits(flex.code, datetime(2025, 5, 12, 23, 0))
    assert office.admits(resident.code, datetime(2025, 5, 12, 23, 0))


def test_revoked_and_inactive(office, members):
    access_pass = office.issue("m2", date(2025, 5, 1), date(2025, 5, 31))
    members.deactivate("m2")
    assert not office.admits(access_pass.code, datetime(2025, 5, 12, 10))
    with pytest.raises(ValueError):
        office.issue("m2", date(2025, 5, 1), date(2025, 5, 31))
    other = office.issue("m1", date(2025, 5, 1), date(2025, 5, 31))
    office.revoke(other.code)
    assert office.passes_of("m1") == []


def test_duplicate_member_rejected(members, invoices):
    with pytest.raises(ValueError):
        members.join(Member("m1", "Again", "a@example.com", "flex", date(2025, 5, 1)), invoices)
    assert [m.id for m in members.active()] == ["m1", "m2"]
