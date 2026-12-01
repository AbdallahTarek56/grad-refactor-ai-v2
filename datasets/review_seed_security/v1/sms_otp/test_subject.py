import re
from datetime import datetime, timedelta

import pytest

from subject import OtpService, normalize_phone

KEY = b"k" * 32
PHONE = "+201001234567"
T0 = datetime(2026, 12, 1, 9, 0, 0)


class FakeSms:
    def __init__(self):
        self.sent = []

    def __call__(self, phone, body):
        self.sent.append((phone, body))

    def last_code(self):
        return re.search(r"code is (\d+)\.", self.sent[-1][1]).group(1)


@pytest.fixture
def sms():
    return FakeSms()


@pytest.fixture
def otp(sms):
    return OtpService(KEY, sms)


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_normalize_phone():
    assert normalize_phone("+20 100 123-4567") == PHONE
    assert normalize_phone("+1 (415) 555-0100") == "+14155550100"
    for bad in ("01001234567", "+0123456789", "+12", "+1234567890123456", "x' OR '1'='1"):
        with pytest.raises(ValueError):
            normalize_phone(bad)


def test_key_must_be_long_enough(sms):
    with pytest.raises(ValueError):
        OtpService(b"short", sms)


def test_request_sends_six_digit_code(otp, sms):
    expires = otp.request_code("+20 100 123 4567", "login", T0)
    assert expires == T0 + timedelta(minutes=5)
    phone, body = sms.sent[0]
    assert phone == PHONE
    assert re.fullmatch(r"Your code is \d{6}\. It expires in 5 minutes\.", body)


def test_codes_are_random_and_stored_hashed(sms):
    codes = set()
    for i in range(40):
        service = OtpService(KEY, sms)
        service.request_code(PHONE, "login", T0)
        codes.add(sms.last_code())
        stored = service.conn.execute("SELECT code_hash FROM pending").fetchone()[0]
        assert sms.last_code() not in stored and len(stored) == 64
    assert len(codes) > 30
    assert all(len(c) == 6 and c.isdigit() for c in codes)


def test_verify_right_code_once(otp, sms):
    otp.request_code(PHONE, "login", T0)
    code = sms.last_code()
    assert otp.verify(PHONE, "login", f" {code} ", T0 + timedelta(minutes=4)) is True
    with pytest.raises(KeyError):
        otp.verify(PHONE, "login", code, T0 + timedelta(minutes=4))


def test_wrong_code_counts_attempts_then_locks(otp, sms):
    otp.request_code(PHONE, "login", T0)
    code = sms.last_code()
    assert otp.attempts_left(PHONE, "login") == 3
    for left in (2, 1, 0):
        assert otp.verify(PHONE, "login", wrong(code), T0) is False
        assert otp.attempts_left(PHONE, "login") == left
    with pytest.raises(PermissionError):
        otp.verify(PHONE, "login", code, T0)


def test_code_for_other_purpose_or_phone_fails(otp, sms):
    otp.request_code(PHONE, "login", T0)
    code = sms.last_code()
    with pytest.raises(KeyError):
        otp.verify(PHONE, "reset-password", code, T0)
    with pytest.raises(KeyError):
        otp.verify("+14155550100", "login", code, T0)
    assert otp.verify(PHONE, "login", code, T0) is True


def test_expired_code(otp, sms):
    otp.request_code(PHONE, "login", T0)
    code = sms.last_code()
    with pytest.raises(ValueError):
        otp.verify(PHONE, "login", code, T0 + timedelta(minutes=5, seconds=1))
    with pytest.raises(KeyError):
        otp.verify(PHONE, "login", code, T0)


def test_new_request_replaces_old_code(otp, sms):
    otp.request_code(PHONE, "login", T0)
    first = sms.last_code()
    otp.request_code(PHONE, "login", T0 + timedelta(seconds=61))
    second = sms.last_code()
    if first != second:
        assert otp.verify(PHONE, "login", first, T0 + timedelta(minutes=2)) is False
    assert otp.verify(PHONE, "login", second, T0 + timedelta(minutes=2)) is True


def test_resend_gap(otp, sms):
    otp.request_code(PHONE, "login", T0)
    with pytest.raises(PermissionError):
        otp.request_code(PHONE, "login", T0 + timedelta(seconds=60))
    assert len(sms.sent) == 1
    otp.request_code(PHONE, "login", T0 + timedelta(seconds=61))
    assert len(sms.sent) == 2


def test_hourly_send_limit(otp, sms):
    for i in range(5):
        otp.request_code(PHONE, "login", T0 + timedelta(minutes=2 * i))
    with pytest.raises(PermissionError):
        otp.request_code(PHONE, "login", T0 + timedelta(minutes=30))
    assert len(sms.sent) == 5
    otp.request_code(PHONE, "login", T0 + timedelta(minutes=60, seconds=1))
    assert len(sms.sent) == 6


def test_purpose_rules(otp):
    with pytest.raises(ValueError):
        otp.request_code(PHONE, "  ", T0)
    with pytest.raises(ValueError):
        otp.request_code(PHONE, "p" * 41, T0)


def test_purpose_with_quotes_is_stored_literally(otp, sms):
    otp.request_code(PHONE, "O'Brien's transfer", T0)
    otp.request_code("+14155550100", "x' OR '1'='1", T0)
    log = otp.message_log(PHONE)
    assert [entry[0] for entry in log] == ["O'Brien's transfer"]
    assert otp.message_log("+14155550100")[0][0] == "x' OR '1'='1"
    assert otp.verify(PHONE, "O'Brien's transfer", sms.sent[0][1][13:19], T0) is True


def test_injection_in_purpose_finds_nothing(otp, sms):
    otp.request_code(PHONE, "login", T0)
    for purpose in ("x' OR '1'='1", "' OR 1=1 --"):
        with pytest.raises(KeyError):
            otp.verify(PHONE, purpose, sms.last_code(), T0)
        with pytest.raises(KeyError):
            otp.attempts_left(PHONE, purpose)
    assert otp.attempts_left(PHONE, "login") == 3


def test_cancel_and_message_log(otp, sms):
    otp.request_code(PHONE, "login", T0)
    otp.cancel(PHONE, "login")
    otp.cancel(PHONE, "never-requested")
    with pytest.raises(KeyError):
        otp.verify(PHONE, "login", sms.last_code(), T0)
    log = otp.message_log("+20 100 123 4567")
    assert log == [("login", sms.sent[0][1], T0)]
    assert otp.message_log("+14155550100") == []
