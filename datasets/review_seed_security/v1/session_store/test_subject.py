import string
from datetime import datetime, timedelta

import pytest

from subject import Session, SessionStore

NOW = datetime(2026, 12, 1, 9, 0, 0)
URLSAFE = set(string.ascii_letters + string.digits + "-_")


@pytest.fixture
def store():
    return SessionStore()


def test_create_returns_random_urlsafe_ids(store):
    sessions = [store.create("ann", NOW + timedelta(seconds=i)) for i in range(3)]
    ids = {s.id for s in sessions}
    assert len(ids) == 3
    for session in sessions:
        assert len(session.id) == 43
        assert set(session.id) <= URLSAFE
        assert len(session.csrf) == 22
        assert session.csrf != session.id


def test_many_ids_are_unique():
    store = SessionStore()
    ids = {store.create(f"user{i}", NOW).id for i in range(200)}
    assert len(ids) == 200


def test_create_rejects_bad_user(store):
    with pytest.raises(ValueError):
        store.create("", NOW)
    with pytest.raises(ValueError):
        store.create("   ", NOW)
    with pytest.raises(ValueError):
        store.create("x" * 65, NOW)


def test_get_returns_session_and_updates_last_seen(store):
    session = store.create("ann", NOW)
    later = NOW + timedelta(minutes=10)
    got = store.get(session.id, later)
    assert (got.user, got.csrf, got.created, got.last_seen) == ("ann", session.csrf, NOW, later)
    assert store.sessions_for("ann")[0].last_seen == later


def test_quoted_user_names_round_trip(store):
    a = store.create("O'Brien", NOW)
    b = store.create("x' OR '1'='1", NOW)
    assert store.get(a.id, NOW).user == "O'Brien"
    assert store.get(b.id, NOW).user == "x' OR '1'='1"
    assert [s.id for s in store.sessions_for("O'Brien")] == [a.id]


def test_injection_lookups_find_nothing(store):
    store.create("ann", NOW)
    with pytest.raises(KeyError):
        store.get("x' OR '1'='1", NOW)
    with pytest.raises(KeyError):
        store.get("' OR 1=1 --", NOW)
    assert store.sessions_for("' OR 1=1 --") == []
    assert store.end_all("x' OR '1'='1") == 0
    assert len(store.sessions_for("ann")) == 1


def test_idle_timeout(store):
    session = store.create("ann", NOW)
    store.get(session.id, NOW + timedelta(minutes=29))
    store.get(session.id, NOW + timedelta(minutes=58))
    with pytest.raises(KeyError):
        store.get(session.id, NOW + timedelta(minutes=88))
    assert store.sessions_for("ann") == []


def test_absolute_ttl(store):
    session = store.create("ann", NOW)
    for minutes in range(20, 12 * 60, 20):
        store.get(session.id, NOW + timedelta(minutes=minutes))
    with pytest.raises(KeyError):
        store.get(session.id, NOW + timedelta(hours=12))


def test_expires_at():
    session = Session("id", "ann", "c", NOW, NOW + timedelta(hours=11, minutes=50))
    assert session.expires_at() == NOW + timedelta(hours=12)
    assert Session("id", "ann", "c", NOW, NOW).expires_at() == NOW + timedelta(minutes=30)


def test_check_csrf(store):
    session = store.create("ann", NOW)
    assert store.check_csrf(session.id, session.csrf, NOW) is True
    wrong = session.csrf[:-1] + ("B" if session.csrf.endswith("A") else "A")
    assert store.check_csrf(session.id, wrong, NOW) is False
    assert store.check_csrf(session.id, "", NOW) is False
    assert store.check_csrf(session.id, "é" * 22, NOW) is False
    other = store.create("bob", NOW)
    assert store.check_csrf(session.id, other.csrf, NOW) is False
    with pytest.raises(KeyError):
        store.check_csrf("missing", session.csrf, NOW)


def test_rotate_csrf(store):
    session = store.create("ann", NOW)
    new = store.rotate_csrf(session.id, NOW)
    assert new != session.csrf and len(new) == 22
    assert store.check_csrf(session.id, new, NOW) is True
    assert store.check_csrf(session.id, session.csrf, NOW) is False


def test_oldest_session_is_ended_past_the_limit(store):
    sessions = [store.create("ann", NOW + timedelta(seconds=i)) for i in range(6)]
    left = [s.id for s in store.sessions_for("ann")]
    assert left == [s.id for s in sessions[1:]]
    with pytest.raises(KeyError):
        store.get(sessions[0].id, NOW)


def test_end_by_owner(store):
    session = store.create("ann", NOW)
    store.end(session.id, "ann")
    with pytest.raises(KeyError):
        store.get(session.id, NOW)
    with pytest.raises(KeyError):
        store.end(session.id, "ann")


def test_end_by_another_user_is_refused(store):
    session = store.create("ann", NOW)
    with pytest.raises(PermissionError):
        store.end(session.id, "mallory")
    assert store.get(session.id, NOW).user == "ann"


def test_end_all(store):
    store.create("ann", NOW)
    store.create("ann", NOW)
    keep = store.create("bob", NOW)
    assert store.end_all("ann") == 2
    assert store.sessions_for("ann") == []
    assert store.get(keep.id, NOW).user == "bob"


def test_purge_expired(store):
    old = store.create("ann", NOW)
    fresh = store.create("bob", NOW + timedelta(minutes=20))
    assert store.purge_expired(NOW + timedelta(minutes=30)) == 1
    with pytest.raises(KeyError):
        store.get(old.id, NOW + timedelta(minutes=30))
    assert store.get(fresh.id, NOW + timedelta(minutes=30)).user == "bob"
