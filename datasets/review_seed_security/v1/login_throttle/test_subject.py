from datetime import datetime, timedelta

import pytest

from subject import LoginService, check_password_rules, hash_password

NOW = datetime(2026, 12, 1, 8, 0)
PASSWORD = "correct horse battery"


@pytest.fixture
def svc():
    s = LoginService()
    s.register("alice", PASSWORD)
    s.register("O'Brien", "x' OR '1'='1 pass")
    return s


def fail(svc, username, times, when=NOW):
    for _ in range(times):
        with pytest.raises(ValueError):
            svc.login(username, "wrong password!", when)


def test_hash_password_is_deterministic_per_salt():
    assert hash_password("secret pass", "aa") == hash_password("secret pass", "aa")
    assert hash_password("secret pass", "aa") != hash_password("secret pass", "ab")
    assert len(hash_password("secret pass", "aa")) == 64


def test_password_rules():
    check_password_rules("long enough pw")
    for bad in ("short", "1234567890123", "p" * 129):
        with pytest.raises(ValueError):
            check_password_rules(bad)


def test_register_stores_salted_hash_not_password(svc):
    salt, pw_hash = svc.conn.execute("SELECT salt, pw_hash FROM users WHERE username = 'alice'").fetchone()
    assert len(salt) == 32
    assert PASSWORD not in pw_hash
    assert pw_hash == hash_password(PASSWORD, salt)


def test_salts_are_unique(svc):
    for i in range(20):
        svc.register(f"user{i}", PASSWORD)
    salts = {row[0] for row in svc.conn.execute("SELECT salt FROM users")}
    assert len(salts) == 22


def test_register_errors(svc):
    with pytest.raises(ValueError):
        svc.register("alice", "another password")
    with pytest.raises(ValueError):
        svc.register("", PASSWORD)
    with pytest.raises(ValueError):
        svc.register("u" * 41, PASSWORD)


def test_login_returns_session(svc):
    token = svc.login("alice", PASSWORD, NOW)
    assert len(token) >= 40
    assert svc.session_user(token, NOW + timedelta(hours=7)) == "alice"
    with pytest.raises(KeyError):
        svc.session_user(token, NOW + timedelta(hours=8))


def test_session_tokens_are_unique(svc):
    tokens = {svc.login("alice", PASSWORD, NOW) for _ in range(15)}
    assert len(tokens) == 15
    assert all(set(t) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_") for t in tokens)


def test_wrong_password_and_unknown_user_look_the_same(svc):
    with pytest.raises(ValueError) as wrong:
        svc.login("alice", "not the password", NOW)
    with pytest.raises(ValueError) as unknown:
        svc.login("nobody", "not the password", NOW)
    assert str(wrong.value) == str(unknown.value) == "wrong username or password"
    assert svc.account("alice").failed == 1


def test_quoted_values_round_trip(svc):
    token = svc.login("O'Brien", "x' OR '1'='1 pass", NOW)
    assert svc.session_user(token, NOW) == "O'Brien"
    assert svc.is_known("O'Brien") is True


def test_injection_usernames_find_nothing(svc):
    for name in ("x' OR '1'='1", "' OR 1=1 --", "alice' --"):
        assert svc.is_known(name) is False
        with pytest.raises(KeyError):
            svc.account(name)
        with pytest.raises(ValueError):
            svc.login(name, PASSWORD, NOW)


def test_lockout_after_five_failures(svc):
    fail(svc, "alice", 4)
    assert svc.is_locked("alice", NOW) is False
    fail(svc, "alice", 1)
    assert svc.account("alice").locked_until == NOW + timedelta(minutes=15)
    with pytest.raises(PermissionError):
        svc.login("alice", PASSWORD, NOW + timedelta(minutes=14))


def test_lock_expires(svc):
    fail(svc, "alice", 5)
    later = NOW + timedelta(minutes=15)
    assert svc.is_locked("alice", later) is False
    assert svc.login("alice", PASSWORD, later)
    assert svc.account("alice").locked_until is None


def test_success_resets_counter(svc):
    fail(svc, "alice", 4)
    svc.login("alice", PASSWORD, NOW)
    fail(svc, "alice", 4)
    assert svc.is_locked("alice", NOW) is False
    assert svc.account("alice").failed == 4


def test_lockout_is_per_account(svc):
    fail(svc, "alice", 5)
    assert svc.login("O'Brien", "x' OR '1'='1 pass", NOW)
    assert svc.is_locked("nobody", NOW) is False


def test_change_password_ends_sessions(svc):
    token = svc.login("alice", PASSWORD, NOW)
    svc.change_password("alice", PASSWORD, "brand new secret", NOW)
    with pytest.raises(KeyError):
        svc.session_user(token, NOW)
    with pytest.raises(ValueError):
        svc.login("alice", PASSWORD, NOW)
    assert svc.login("alice", "brand new secret", NOW)


def test_change_password_needs_old_password(svc):
    with pytest.raises(ValueError):
        svc.change_password("alice", "guess guess guess", "brand new secret", NOW)
    with pytest.raises(ValueError):
        svc.change_password("alice", PASSWORD, "short", NOW)
    assert svc.login("alice", PASSWORD, NOW)
