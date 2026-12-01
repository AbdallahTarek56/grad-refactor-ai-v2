import re
from datetime import datetime, timedelta

import pytest

from subject import ChatServer, Message

T0 = datetime(2026, 12, 1, 18, 5)


@pytest.fixture
def chat():
    return ChatServer()


@pytest.fixture
def room(chat):
    room_id, invite = chat.create_room("alice", "Book club")
    chat.join(room_id, "bob", invite)
    return room_id, invite


def test_create_room_returns_id_and_invite(chat):
    room_id, invite = chat.create_room("alice", "  General  ")
    assert room_id == 1
    assert re.fullmatch(r"[A-Za-z0-9_-]{16}", invite)
    assert chat.members(1, "alice") == ["alice"]


def test_create_room_rules(chat):
    with pytest.raises(ValueError):
        chat.create_room("alice", "   ")
    with pytest.raises(ValueError):
        chat.create_room("alice", "n" * 51)
    with pytest.raises(ValueError):
        chat.create_room("", "General")
    assert chat.create_room("alice", "n" * 50)[0] == 1


def test_invites_are_unique(chat):
    invites = {chat.create_room("alice", f"room {i}")[1] for i in range(100)}
    assert len(invites) == 100


def test_join_needs_the_right_invite(chat, room):
    room_id, invite = room
    for wrong in ("", invite[:-1], invite + "x", "x' OR '1'='1"):
        with pytest.raises(PermissionError):
            chat.join(room_id, "mallory", wrong)
    assert chat.members(room_id, "alice") == ["alice", "bob"]
    chat.join(room_id, "bob", invite)
    assert chat.members(room_id, "bob") == ["alice", "bob"]


def test_join_unknown_room(chat):
    with pytest.raises(KeyError):
        chat.join(7, "bob", "whatever")


def test_rotate_invite_owner_only(chat, room):
    room_id, old = room
    with pytest.raises(PermissionError):
        chat.rotate_invite(room_id, "bob")
    new = chat.rotate_invite(room_id, "alice")
    assert new != old
    with pytest.raises(PermissionError):
        chat.join(room_id, "carol", old)
    chat.join(room_id, "carol", new)
    assert "carol" in chat.members(room_id, "alice")


def test_room_member_limit(chat):
    room_id, invite = chat.create_room("owner", "Big")
    for i in range(99):
        chat.join(room_id, f"user{i:02d}", invite)
    with pytest.raises(ValueError):
        chat.join(room_id, "late", invite)
    assert len(chat.members(room_id, "owner")) == 100


def test_post_and_history(chat, room):
    room_id, _ = room
    first = chat.post(room_id, "alice", "Hi all", T0)
    second = chat.post(room_id, "bob", "Hello", T0 + timedelta(minutes=1))
    assert chat.history(room_id, "bob") == [
        Message(first, "alice", "Hi all", T0),
        Message(second, "bob", "Hello", T0 + timedelta(minutes=1)),
    ]
    assert chat.history(room_id, "alice", before_id=second) == [Message(first, "alice", "Hi all", T0)]


def test_history_pages(chat, room):
    room_id, _ = room
    ids = [chat.post(room_id, "alice", f"m{i}", T0) for i in range(60)]
    page = chat.history(room_id, "alice")
    assert [m.id for m in page] == ids[10:]
    assert [m.id for m in chat.history(room_id, "alice", before_id=page[0].id)] == ids[:10]


def test_message_limits(chat, room):
    room_id, _ = room
    with pytest.raises(ValueError):
        chat.post(room_id, "alice", "   ", T0)
    with pytest.raises(ValueError):
        chat.post(room_id, "alice", "x" * 1001, T0)
    assert chat.post(room_id, "alice", "x" * 1000, T0) == 1


def test_non_members_cannot_read_or_post(chat, room):
    room_id, _ = room
    chat.post(room_id, "alice", "secret plans", T0)
    with pytest.raises(PermissionError):
        chat.post(room_id, "mallory", "hi", T0)
    with pytest.raises(PermissionError):
        chat.history(room_id, "mallory")
    with pytest.raises(PermissionError):
        chat.members(room_id, "mallory")
    with pytest.raises(PermissionError):
        chat.transcript_html(room_id, "mallory")
    assert len(chat.history(room_id, "alice")) == 1


def test_delete_message_rules(chat, room):
    room_id, invite = room
    chat.join(room_id, "carol", invite)
    by_bob = chat.post(room_id, "bob", "oops", T0)
    by_carol = chat.post(room_id, "carol", "keep", T0)
    with pytest.raises(PermissionError):
        chat.delete_message(room_id, "carol", by_bob)
    chat.delete_message(room_id, "bob", by_bob)
    chat.delete_message(room_id, "alice", by_carol)
    assert chat.history(room_id, "alice") == []
    with pytest.raises(KeyError):
        chat.delete_message(room_id, "alice", by_bob)


def test_delete_message_from_other_room(chat, room):
    room_id, _ = room
    other, _ = chat.create_room("mallory", "Mine")
    msg = chat.post(room_id, "bob", "hello", T0)
    with pytest.raises(KeyError):
        chat.delete_message(other, "mallory", msg)
    assert len(chat.history(room_id, "bob")) == 1


def test_quotes_stored_literally(chat):
    room_id, invite = chat.create_room("O'Brien", "x' OR '1'='1")
    chat.join(room_id, "' OR 1=1 --", invite)
    chat.post(room_id, "O'Brien", "it's fine", T0)
    assert chat.members(room_id, "O'Brien") == ["' OR 1=1 --", "O'Brien"]
    assert chat.history(room_id, "' OR 1=1 --")[0].body == "it's fine"
    with pytest.raises(PermissionError):
        chat.history(room_id, "x' OR '1'='1")


def test_transcript_html_escapes(chat, room):
    room_id, _ = room
    chat.post(room_id, "bob", "<script>alert(1)</script>", T0)
    chat.post(room_id, "alice", '"><img src=x onerror=alert(1)>', T0 + timedelta(minutes=2))
    page = chat.transcript_html(room_id, "alice")
    assert page.startswith("<h2>Book club</h2><ul>")
    assert "<li><time>18:05</time> <b>bob</b>: &lt;script&gt;alert(1)&lt;/script&gt;</li>" in page
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in page
    assert "<script>" not in page and "<img" not in page


def test_transcript_escapes_room_name_and_author(chat):
    room_id, _ = chat.create_room("<i>eve</i>", "<b>club</b>")
    chat.post(room_id, "<i>eve</i>", "hi", T0)
    page = chat.transcript_html(room_id, "<i>eve</i>")
    assert page == "<h2>&lt;b&gt;club&lt;/b&gt;</h2><ul><li><time>18:05</time> <b>&lt;i&gt;eve&lt;/i&gt;</b>: hi</li></ul>"
