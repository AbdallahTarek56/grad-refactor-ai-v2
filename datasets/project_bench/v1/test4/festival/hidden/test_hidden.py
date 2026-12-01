import logging
from datetime import datetime

import pytest

from festival.models import Film, Guest, Screening, Venue
from festival.schedule import Schedule, ScheduleConflict
from festival.storage import load_programme
from festival.tickets import TicketOffice, book_jury
from festival.voting import Award, BallotError, Tally

HALL = Venue("v1", "Hall", 100, changeover_minutes=15)
SALT = Film("f1", "Salt Road", "L. Haddad", 100)
DUNES = Film("f2", "Dunes", "A. Karim", 105)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 5, 12, hour, minute)


def five_person_award() -> Award:
    return Award("gold", "Golden Reel", frozenset({"j1", "j2", "j3", "j4", "j5"}), ("f1", "f2"))


def test_B1_screening_running_into_a_later_one_is_refused():
    programme = Schedule()
    programme.add(Screening("late", SALT, HALL, at(20)))
    with pytest.raises(ScheduleConflict):
        programme.add(Screening("early", SALT, HALL, at(18, 30)))
    assert [s.screening_id for s in programme] == ["late"]


def test_B1_screening_covering_a_later_one_is_refused():
    programme = Schedule()
    programme.add(Screening("short", Film("f9", "Kites", "R. Lin", 20), HALL, at(19)))
    with pytest.raises(ScheduleConflict):
        programme.add(Screening("long", DUNES, HALL, at(18)))


def test_keep_back_to_back_after_changeover_is_allowed():
    programme = Schedule()
    programme.add(Screening("second", SALT, HALL, at(20)))
    programme.add(Screening("first", DUNES, HALL, at(18)))
    programme.add(Screening("third", DUNES, HALL, at(21, 55)))
    assert [s.screening_id for s in programme] == ["first", "second", "third"]


def test_keep_clash_with_earlier_screening_still_refused():
    programme = Schedule()
    programme.add(Screening("first", DUNES, HALL, at(18)))
    with pytest.raises(ScheduleConflict):
        programme.add(Screening("second", SALT, HALL, at(19, 50)))


def _office(capacity: int) -> TicketOffice:
    programme = Schedule()
    programme.add(Screening("s1", SALT, Venue("v2", "Box", capacity), at(19)))
    return TicketOffice(programme)


def test_B2_book_jury_starts_a_fresh_list_each_call():
    jurors = [Guest(f"j{i}", f"Juror {i}", "jury") for i in range(3)]
    first = book_jury(_office(20), jurors, ["s1"])
    assert first == ["j2@s1"]
    second = book_jury(_office(20), jurors[:1], ["s1"])
    assert second == []


def test_keep_book_jury_extends_the_given_list():
    jurors = [Guest(f"j{i}", f"Juror {i}", "jury") for i in range(3)]
    kept = ["old@s0"]
    assert book_jury(_office(20), jurors, ["s1"], kept) == ["old@s0", "j2@s1"]


def test_B3_quorum_is_two_thirds_rounded_up():
    tally = Tally(five_person_award())
    for i in range(1, 4):
        tally.submit(Guest(f"j{i}", f"Juror {i}", "jury"), ["f1"])
    assert not tally.has_quorum()
    tally.submit(Guest("j4", "Juror 4", "jury"), ["f2"])
    assert tally.has_quorum()


def test_B3_winner_refused_without_quorum():
    tally = Tally(five_person_award())
    for i in range(1, 4):
        tally.submit(Guest(f"j{i}", f"Juror {i}", "jury"), ["f2", "f1"])
    tally.close()
    with pytest.raises(BallotError):
        tally.winner()


def test_keep_quorum_of_six():
    award = Award("x", "X", frozenset({f"j{i}" for i in range(6)}), ("f1", "f2"))
    tally = Tally(award)
    for i in range(4):
        tally.submit(Guest(f"j{i}", "J", "jury"), ["f1"])
    assert tally.has_quorum()


def test_S1_juror_of_another_award_cannot_vote():
    tally = Tally(five_person_award())
    outsider = Guest("j99", "Other Jury", "jury")
    with pytest.raises(BallotError):
        tally.submit(outsider, ["f1"])
    assert tally.ballots == {}


def test_keep_member_of_the_jury_can_vote_again():
    tally = Tally(five_person_award())
    member = Guest("j3", "Noor", "jury")
    tally.submit(member, ["f1", "f2"])
    tally.submit(member, ["f2"])
    assert tally.ballots == {"j3": ("f2",)}


def test_keep_standings_break_ties_on_first_places():
    award = Award("a", "A", frozenset({"j1", "j2", "j3"}), ("f1", "f2", "f3", "f4"))
    tally = Tally(award)
    tally.submit(Guest("j1", "A", "jury"), ["f4"])
    tally.submit(Guest("j2", "B", "jury"), ["f1", "f3"])
    tally.submit(Guest("j3", "C", "jury"), ["f2", "f1", "f3"])
    assert [film for film, _ in tally.standings()] == ["f1", "f2", "f4", "f3"]


def test_keep_waitlist_is_served_in_order_after_cancel():
    office = _office(100)
    office.request(Guest("p1", "Tom", "press"), "s1", seats=12)
    office.request(Guest("p2", "Ada", "press"), "s1", seats=3)
    assert office.request(Guest("p3", "Eli", "press"), "s1", seats=10) is None
    assert office.request(Guest("p4", "Mo", "press"), "s1", seats=2) is None
    assert office.request(Guest("p5", "Kai", "press"), "s1", seats=1) is None
    office.cancel("s1", "p2")
    assert office.holders("s1") == ["p1", "p4", "p5"]
    assert [g.guest_id for g, _ in office.waitlist["s1"]] == ["p3"]
    office.cancel("s1", "p1")
    assert office.holders("s1") == ["p4", "p5", "p3"]
    assert office.waitlist["s1"] == []


def test_keep_load_logs_and_reraises(tmp_path, caplog):
    path = tmp_path / "programme.json"
    path.write_text('{"films": []}', encoding="utf-8")
    with caplog.at_level(logging.ERROR, logger="festival.storage"):
        with pytest.raises(KeyError):
            load_programme(path)
    assert str(path) in caplog.text


def test_keep_missing_file_is_reraised(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_programme(tmp_path / "nope.json")
