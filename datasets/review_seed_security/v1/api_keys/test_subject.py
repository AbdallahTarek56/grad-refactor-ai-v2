from datetime import datetime, timedelta

import pytest

from subject import ApiKeyStore, hash_secret, split_key

NOW = datetime(2026, 12, 1, 8, 30)
URLSAFE = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


@pytest.fixture
def store():
    return ApiKeyStore()


def test_issued_key_shape(store):
    key = store.issue("ana", "ci", ["read"], NOW)
    prefix, key_id, secret = key.split("_", 2)
    assert prefix == "pk"
    assert len(key_id) == 8 and set(key_id) <= set("0123456789abcdef")
    assert len(secret) == 43 and set(secret) <= URLSAFE


def test_keys_are_unique(store):
    keys = set()
    for owner in range(30):
        for _ in range(3):
            keys.add(store.issue(f"user{owner}", "k", ["read"], NOW))
    assert len(keys) == 90
    assert len({split_key(k)[0] for k in keys}) == 90


def test_only_hash_is_stored(store):
    key = store.issue("ana", "ci", ["read"], NOW)
    key_id, secret = split_key(key)
    stored = store.conn.execute("SELECT secret_hash FROM api_keys").fetchone()[0]
    assert secret not in stored
    assert stored == hash_secret(secret)


def test_split_key():
    assert split_key(" pk_0a1b2c3d_abc_def ") == ("0a1b2c3d", "abc_def")
    for bad in ("", "pk_0a1b2c3d_", "sk_0a1b2c3d_abc", "pk_0a1b_abc", "pk0a1b2c3dabc"):
        with pytest.raises(ValueError):
            split_key(bad)


def test_verify_right_and_wrong_secret(store):
    key = store.issue("ana", "ci", ["read", "write"], NOW)
    record = store.verify(key, NOW)
    assert (record.owner, record.label, record.scopes) == ("ana", "ci", ("read", "write"))
    with pytest.raises(ValueError):
        store.verify(key[:-1] + ("A" if key[-1] != "A" else "B"), NOW)
    with pytest.raises(ValueError):
        store.verify(key + "x", NOW)


def test_unknown_id_looks_like_wrong_secret(store):
    store.issue("ana", "ci", ["read"], NOW)
    with pytest.raises(ValueError):
        store.verify("pk_00000000_whatever", NOW)


def test_injection_in_key_id_finds_nothing(store):
    store.issue("ana", "ci", ["read"], NOW)
    with pytest.raises(ValueError):
        store.verify("pk_' OR 1=1_secret", NOW)
    with pytest.raises(KeyError):
        store.revoke("ana", "x' OR '1'='1")
    assert store.verify(store.issue("ana", "two", ["read"], NOW), NOW).owner == "ana"


def test_quotes_in_owner_and_label(store):
    key = store.issue("O'Brien", "x' OR '1'='1", ["read"], NOW)
    record = store.verify(key, NOW)
    assert (record.owner, record.label) == ("O'Brien", "x' OR '1'='1")
    assert [k.label for k in store.keys_for("O'Brien")] == ["x' OR '1'='1"]
    assert store.keys_for("' OR 1=1 --") == []


def test_scope_allow_list(store):
    for scopes in ([], ["root"], ["read", "Write"], ["read", "*"]):
        with pytest.raises(ValueError):
            store.issue("ana", "ci", scopes, NOW)
    key = store.issue("ana", "ci", ["write", "read", "read"], NOW)
    assert store.verify(key, NOW).scopes == ("read", "write")


def test_label_rules(store):
    with pytest.raises(ValueError):
        store.issue("ana", "  ", ["read"], NOW)
    with pytest.raises(ValueError):
        store.issue("ana", "x" * 61, ["read"], NOW)
    assert store.issue("ana", "x" * 60, ["read"], NOW).startswith("pk_")


def test_authorize_checks_scope(store):
    key = store.issue("ana", "ci", ["read"], NOW)
    assert store.authorize(key, "read", NOW).last_used == NOW
    with pytest.raises(PermissionError):
        store.authorize(key, "write", NOW)
    with pytest.raises(PermissionError):
        store.authorize(key, "admin", NOW)
    assert store.keys_for("ana")[0].last_used == NOW


def test_expiry_is_inclusive(store):
    key = store.issue("ana", "ci", ["read"], NOW)
    assert store.verify(key, NOW + timedelta(days=90)).owner == "ana"
    with pytest.raises(PermissionError):
        store.verify(key, NOW + timedelta(days=90, seconds=1))


def test_owner_revokes(store):
    key = store.issue("ana", "ci", ["read"], NOW)
    key_id = split_key(key)[0]
    store.revoke("ana", key_id)
    with pytest.raises(PermissionError):
        store.authorize(key, "read", NOW)
    assert store.keys_for("ana")[0].revoked is True


def test_other_user_cannot_revoke(store):
    key = store.issue("ana", "ci", ["read"], NOW)
    with pytest.raises(PermissionError):
        store.revoke("bob", split_key(key)[0])
    assert store.authorize(key, "read", NOW).revoked is False
    with pytest.raises(KeyError):
        store.revoke("ana", "deadbeef")


def test_live_key_limit(store):
    keys = [store.issue("ana", f"k{i}", ["read"], NOW) for i in range(5)]
    with pytest.raises(ValueError):
        store.issue("ana", "k5", ["read"], NOW)
    assert store.issue("bob", "k0", ["read"], NOW)
    store.revoke("ana", split_key(keys[0])[0])
    store.issue("ana", "k5", ["read"], NOW)
    assert store.live_count("ana", NOW) == 5
    assert store.live_count("ana", NOW + timedelta(days=91)) == 0
    store.issue("ana", "later", ["read"], NOW + timedelta(days=91))


def test_keys_for_orders_by_label(store):
    store.issue("ana", "zeta", ["read"], NOW)
    store.issue("ana", "alpha", ["billing"], NOW)
    store.issue("bob", "beta", ["read"], NOW)
    assert [k.label for k in store.keys_for("ana")] == ["alpha", "zeta"]
    assert store.keys_for("ana")[0].scopes == ("billing",)
