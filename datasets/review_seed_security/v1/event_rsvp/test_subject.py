import string
from datetime import datetime, timedelta

import pytest

from subject import Event, RsvpBook

DEADLINE = datetime(2026, 12, 20, 18, 0)
NOW = datetime(2026, 12, 1, 9, 0)


@pytest.fixture
def book():
    b = RsvpBook()
    b.create_event("rania", "Winter meetup", 3, DEADLINE)
    return b


def test_create_and_get_event(book):
    assert book.get_event(1) == Event(1, "rania", "Winter meetup", 3, DEADLINE, False)
    with pytest.raises(KeyError):
        book.get_event(2)


def test_create_event_validation():
    b = RsvpBook()
    with pytest.raises(ValueError):
        b.create_event("rania", " ", 10, DEADLINE)
    with pytest.raises(ValueError):
        b.create_event("rania", "Party", 0, DEADLINE)
    with pytest.raises(ValueError):
        b.create_event("rania", "Party", 501, DEADLINE)


def test_quotes_are_stored_literally():
    b = RsvpBook()
    b.create_event("O'Brien", "x' OR '1'='1", 5, DEADLINE)
    b.invite(1, "O'Brien", "o'brien@mail.example")
    assert b.get_event(1).title == "x' OR '1'='1"
    assert b.attendees(1, "O'Brien") == [("o'brien@mail.example", "pending", 0)]


def test_invite_link_format_and_tokens(book):
    links = [book.invite(1, "rania", f"guest{i}@mail.example") for i in range(30)]
    tokens = [link.split(".", 1)[1] for link in links]
    assert [link.split(".", 1)[0] for link in links] == [str(i) for i in range(1, 31)]
    assert len(set(tokens)) == 30
    allowed = set(string.ascii_letters + string.digits + "-_")
    assert all(len(t) == 32 and set(t) <= allowed for t in tokens)


def test_token_is_not_stored_in_clear(book):
    link = book.invite(1, "rania", "sara@mail.example")
    token = link.split(".", 1)[1]
    stored = book.conn.execute("SELECT token_hash FROM invitations").fetchone()[0]
    assert token not in stored
    assert len(stored) == 64


def test_only_organizer_invites(book):
    with pytest.raises(PermissionError):
        book.invite(1, "mallory", "friend@mail.example")
    assert book.attendees(1, "rania") == []
    with pytest.raises(ValueError):
        book.invite(1, "rania", "no-at-sign")


def test_respond_with_link(book):
    link = book.invite(1, "rania", " Sara@Mail.Example ")
    book.respond(link, "yes", NOW, plus_ones=1)
    assert book.attendees(1, "rania") == [("sara@mail.example", "yes", 1)]
    assert book.seats_taken(1) == 2
    book.respond(link, "no", NOW)
    assert book.seats_taken(1) == 0


def test_wrong_tokens_are_refused(book):
    link = book.invite(1, "rania", "sara@mail.example")
    other = book.invite(1, "rania", "omar@mail.example")
    sara_id, sara_token = link.split(".", 1)
    for bad in (f"{sara_id}.{other.split('.', 1)[1]}", f"{sara_id}.", f"{sara_id}.{sara_token[:-1]}x", "99." + sara_token,
                "x' OR '1'='1", "1 OR 1=1." + sara_token, ""):
        with pytest.raises(PermissionError):
            book.respond(bad, "yes", NOW)
    assert book.seats_taken(1) == 0


def test_reinvite_replaces_token(book):
    old = book.invite(1, "rania", "sara@mail.example")
    book.respond(old, "yes", NOW)
    new = book.invite(1, "rania", "SARA@mail.example")
    assert new.split(".")[0] == old.split(".")[0]
    with pytest.raises(PermissionError):
        book.respond(old, "no", NOW)
    assert book.attendees(1, "rania") == [("sara@mail.example", "pending", 0)]
    book.respond(new, "maybe", NOW)


def test_answer_validation(book):
    link = book.invite(1, "rania", "sara@mail.example")
    with pytest.raises(ValueError):
        book.respond(link, "YES", NOW)
    with pytest.raises(ValueError):
        book.respond(link, "yes", NOW, plus_ones=3)
    with pytest.raises(ValueError):
        book.respond(link, "maybe", NOW, plus_ones=1)
    with pytest.raises(ValueError):
        book.respond(link, "yes", NOW, plus_ones=-1)


def test_deadline(book):
    link = book.invite(1, "rania", "sara@mail.example")
    book.respond(link, "yes", DEADLINE)
    with pytest.raises(ValueError):
        book.respond(link, "no", DEADLINE + timedelta(minutes=1))
    assert book.attendees(1, "rania")[0][1] == "yes"


def test_capacity_is_enforced(book):
    first = book.invite(1, "rania", "a@mail.example")
    second = book.invite(1, "rania", "b@mail.example")
    book.respond(first, "yes", NOW, plus_ones=1)
    with pytest.raises(ValueError):
        book.respond(second, "yes", NOW, plus_ones=1)
    book.respond(second, "yes", NOW)
    assert book.seats_taken(1) == 3
    book.respond(first, "yes", NOW, plus_ones=0)
    assert book.seats_taken(1) == 2


def test_organizer_changes_capacity(book):
    link = book.invite(1, "rania", "a@mail.example")
    book.respond(link, "yes", NOW, plus_ones=2)
    with pytest.raises(ValueError):
        book.set_capacity(1, "rania", 2)
    book.set_capacity(1, "rania", 10)
    assert book.get_event(1).capacity == 10


def test_others_cannot_change_or_cancel(book):
    with pytest.raises(PermissionError):
        book.set_capacity(1, "mallory", 100)
    with pytest.raises(PermissionError):
        book.cancel_event(1, "mallory")
    assert book.get_event(1) == Event(1, "rania", "Winter meetup", 3, DEADLINE, False)


def test_attendee_list_is_organizer_only(book):
    book.respond(book.invite(1, "rania", "zed@mail.example"), "maybe", NOW)
    book.invite(1, "rania", "amy@mail.example")
    assert book.attendees(1, "rania") == [("amy@mail.example", "pending", 0), ("zed@mail.example", "maybe", 0)]
    with pytest.raises(PermissionError):
        book.attendees(1, "zed@mail.example")


def test_cancelled_event_takes_no_replies(book):
    link = book.invite(1, "rania", "sara@mail.example")
    book.cancel_event(1, "rania")
    assert book.get_event(1).cancelled is True
    with pytest.raises(ValueError):
        book.respond(link, "yes", NOW)


def test_guest_list_limit():
    b = RsvpBook()
    b.create_event("rania", "Big fair", 500, DEADLINE)
    for i in range(1000):
        b.invite(1, "rania", f"g{i}@mail.example")
    with pytest.raises(ValueError):
        b.invite(1, "rania", "late@mail.example")
    assert b.invite(1, "rania", "g5@mail.example").startswith("6.")
