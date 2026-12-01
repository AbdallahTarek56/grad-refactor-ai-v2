from datetime import datetime, timedelta

import pytest

from subject import (
    PasswordResetService,
    hash_password,
    make_reset_code,
    normalize_email,
)

NOW = datetime(2026, 12, 1, 9, 0)
OLD_PW = "correct horse battery"
NEW_PW = "staple-and-paper-42"


@pytest.fixture
def svc():
    s = PasswordResetService()
    s.register("Ana@Example.com", OLD_PW)
    return s


def test_normalize_email():
    assert normalize_email("  Ana@Example.COM ") == "ana@example.com"
    for bad in ("", "ana", "@example.com", "ana@", "a@b@c"):
        with pytest.raises(ValueError):
            normalize_email(bad)


def test_reset_codes_are_random_and_well_formed():
    codes = {make_reset_code() for _ in range(300)}
    assert len(codes) == 300
    for code in codes:
        assert len(code) == 8
        assert set(code) <= set("ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
        assert not set(code) & set("01OI")


def test_hash_password_depends_on_salt():
    a = hash_password("secret-value", b"salt-1")
    assert a == hash_password("secret-value", b"salt-1")
    assert a != hash_password("secret-value", b"salt-2")
    assert len(a) == 64


def test_register_and_check_password(svc):
    assert svc.check_password("ana@example.com", OLD_PW) is True
    assert svc.check_password(" ANA@example.com", OLD_PW) is True
    assert svc.check_password("ana@example.com", OLD_PW + "x") is False
    assert svc.check_password("bob@example.com", OLD_PW) is False


def test_password_is_not_stored_in_plain_text(svc):
    rows = svc.conn.execute("SELECT salt, password_hash FROM users").fetchall()
    assert len(rows) == 1
    assert OLD_PW not in rows[0][1]
    assert len(rows[0][0]) == 32


def test_register_rules(svc):
    with pytest.raises(ValueError):
        svc.register("ana@EXAMPLE.com", "another password")
    with pytest.raises(ValueError):
        svc.register("bob@example.com", "short")
    with pytest.raises(ValueError):
        svc.register("bob@example.com", "x" * 129)
    assert svc.register("bob@example.com", "x" * 128) == 2


def test_quotes_in_email_are_stored_literally(svc):
    svc.register("o'brien@example.com", "pw-of-obrien-1")
    svc.register("x' OR '1'='1@example.com", "pw-of-weird-1")
    assert svc.check_password("o'brien@example.com", "pw-of-obrien-1") is True
    assert svc.check_password("x' OR '1'='1@example.com", "pw-of-weird-1") is True
    assert svc.check_password("x' OR '1'='1", OLD_PW) is False
    assert svc.check_password("' OR 1=1 --", OLD_PW) is False


def test_injection_email_finds_no_user(svc):
    with pytest.raises(KeyError):
        svc.request_reset("x' OR '1'='1@example.com", NOW)
    with pytest.raises(KeyError):
        svc.request_reset("a@' OR 1=1 --", NOW)


def test_request_reset_unknown_or_invalid_email(svc):
    with pytest.raises(KeyError):
        svc.request_reset("bob@example.com", NOW)
    with pytest.raises(ValueError):
        svc.request_reset("not-an-email", NOW)


def test_confirm_reset_changes_password_once(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    assert reset.email == "ana@example.com"
    assert reset.expires_at == datetime(2026, 12, 1, 9, 15)
    svc.confirm_reset("ana@example.com", reset.code, NEW_PW, NOW + timedelta(minutes=5))
    assert svc.check_password("ana@example.com", NEW_PW) is True
    assert svc.check_password("ana@example.com", OLD_PW) is False
    with pytest.raises(KeyError):
        svc.confirm_reset("ana@example.com", reset.code, "yet another pw", NOW)


def test_code_is_stored_hashed(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    stored = svc.conn.execute("SELECT code_hash FROM reset_codes").fetchone()[0]
    assert reset.code not in stored
    assert len(stored) == 64


def test_code_is_case_insensitive(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    svc.confirm_reset("ana@example.com", f" {reset.code.lower()} ", NEW_PW, NOW)
    assert svc.check_password("ana@example.com", NEW_PW) is True


def test_wrong_code_keeps_password(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    wrong = "22222222" if reset.code != "22222222" else "33333333"
    with pytest.raises(ValueError):
        svc.confirm_reset("ana@example.com", wrong, NEW_PW, NOW)
    assert svc.check_password("ana@example.com", OLD_PW) is True
    assert svc.has_pending("ana@example.com", NOW) is True


def test_expiry_is_inclusive(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    with pytest.raises(ValueError):
        svc.confirm_reset("ana@example.com", reset.code, NEW_PW, NOW + timedelta(minutes=15, seconds=1))
    svc.confirm_reset("ana@example.com", reset.code, NEW_PW, NOW + timedelta(minutes=15))
    assert svc.check_password("ana@example.com", NEW_PW) is True


def test_attempt_limit_locks_the_code(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    wrong = "22222222" if reset.code != "22222222" else "33333333"
    for _ in range(5):
        with pytest.raises(ValueError):
            svc.confirm_reset("ana@example.com", wrong, NEW_PW, NOW)
    with pytest.raises(PermissionError):
        svc.confirm_reset("ana@example.com", reset.code, NEW_PW, NOW)
    assert svc.check_password("ana@example.com", OLD_PW) is True
    assert svc.has_pending("ana@example.com", NOW) is False
    fresh = svc.request_reset("ana@example.com", NOW)
    svc.confirm_reset("ana@example.com", fresh.code, NEW_PW, NOW)
    assert svc.check_password("ana@example.com", NEW_PW) is True


def test_new_request_replaces_old_code(svc):
    first = svc.request_reset("ana@example.com", NOW)
    second = svc.request_reset("ana@example.com", NOW + timedelta(minutes=1))
    if first.code != second.code:
        with pytest.raises(ValueError):
            svc.confirm_reset("ana@example.com", first.code, NEW_PW, NOW)
    svc.confirm_reset("ana@example.com", second.code, NEW_PW, NOW)
    assert svc.conn.execute("SELECT COUNT(*) FROM reset_codes").fetchone()[0] == 0


def test_bad_new_password_does_not_use_the_code(svc):
    reset = svc.request_reset("ana@example.com", NOW)
    with pytest.raises(ValueError):
        svc.confirm_reset("ana@example.com", reset.code, "short", NOW)
    svc.confirm_reset("ana@example.com", reset.code, NEW_PW, NOW)


def test_confirm_without_request(svc):
    with pytest.raises(KeyError):
        svc.confirm_reset("ana@example.com", "ABCDEFGH", NEW_PW, NOW)
    assert svc.has_pending("ana@example.com", NOW) is False


def test_has_pending_and_purge_expired(svc):
    svc.register("bob@example.com", "bob password 1")
    svc.request_reset("ana@example.com", NOW)
    svc.request_reset("bob@example.com", NOW + timedelta(minutes=30))
    later = NOW + timedelta(minutes=20)
    assert svc.has_pending("ana@example.com", later) is False
    assert svc.has_pending("bob@example.com", later) is True
    assert svc.purge_expired(later) == 1
    assert svc.purge_expired(later) == 0
    assert svc.has_pending("bob@example.com", later) is True
