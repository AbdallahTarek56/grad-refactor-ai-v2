from datetime import datetime, timedelta

import pytest

from subject import EmailVerifier, normalize_email, render_email, safe_redirect

NOW = datetime(2026, 12, 1, 8, 0, 0)
EMAIL = "Ann@Example.com"


@pytest.fixture
def verifier():
    return EmailVerifier()


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_normalize_email():
    assert normalize_email("  Ann@Example.COM ") == "ann@example.com"
    for bad in ("ann", "@example.com", "ann@", "ann@localhost", "a@b@c.com", "a@.", "x" * 250 + "@a.com"):
        with pytest.raises(ValueError):
            normalize_email(bad)


def test_codes_are_six_random_digits(verifier):
    codes = set()
    for i in range(300):
        code = verifier.start(f"user{i}@example.com", NOW)
        assert len(code) == 6 and code.isdigit()
        codes.add(code)
    assert len(codes) > 250


def test_only_the_hash_is_stored(verifier):
    code = verifier.start(EMAIL, NOW)
    stored = verifier.pending["ann@example.com"]
    assert code not in stored.code_hash and len(stored.code_hash) == 64


def test_check_right_code(verifier):
    code = verifier.start(EMAIL, NOW)
    assert verifier.check("ann@example.com", code, NOW + timedelta(minutes=14)) is True
    assert verifier.is_verified(EMAIL)
    assert "ann@example.com" not in verifier.pending


def test_check_wrong_codes_count_attempts(verifier):
    code = verifier.start(EMAIL, NOW)
    assert verifier.check(EMAIL, wrong(code), NOW) is False
    assert verifier.check(EMAIL, "12345", NOW) is False
    assert verifier.check(EMAIL, "abcdef", NOW) is False
    assert verifier.check(EMAIL, "١" * 6, NOW) is False
    assert verifier.attempts_left(EMAIL) == 1
    assert not verifier.is_verified(EMAIL)


def test_lockout_after_five_wrong_codes(verifier):
    code = verifier.start(EMAIL, NOW)
    for _ in range(5):
        assert verifier.check(EMAIL, wrong(code), NOW) is False
    with pytest.raises(PermissionError):
        verifier.check(EMAIL, code, NOW)
    assert not verifier.is_verified(EMAIL)


def test_new_code_resets_lockout(verifier):
    code = verifier.start(EMAIL, NOW)
    for _ in range(5):
        verifier.check(EMAIL, wrong(code), NOW)
    later = NOW + timedelta(seconds=60)
    new = verifier.start(EMAIL, later)
    assert verifier.attempts_left(EMAIL) == 5
    assert verifier.check(EMAIL, new, later) is True


def test_old_code_stops_working_after_resend(verifier):
    old = verifier.start(EMAIL, NOW)
    new = verifier.start(EMAIL, NOW + timedelta(minutes=2))
    if old != new:
        assert verifier.check(EMAIL, old, NOW + timedelta(minutes=2)) is False
    assert verifier.check(EMAIL, new, NOW + timedelta(minutes=2)) is True


def test_resend_cooldown(verifier):
    verifier.start(EMAIL, NOW)
    with pytest.raises(PermissionError):
        verifier.start(EMAIL, NOW + timedelta(seconds=59))
    verifier.start(EMAIL, NOW + timedelta(seconds=60))


def test_expired_code(verifier):
    code = verifier.start(EMAIL, NOW)
    with pytest.raises(ValueError):
        verifier.check(EMAIL, code, NOW + timedelta(minutes=15))
    with pytest.raises(KeyError):
        verifier.check(EMAIL, code, NOW + timedelta(minutes=16))


def test_start_refuses_verified_and_unknown_check(verifier):
    code = verifier.start(EMAIL, NOW)
    verifier.check(EMAIL, code, NOW)
    with pytest.raises(ValueError):
        verifier.start(EMAIL, NOW + timedelta(hours=1))
    with pytest.raises(KeyError):
        verifier.check("bob@example.com", "000000", NOW)


def test_safe_redirect_keeps_allowed_targets():
    assert safe_redirect("/welcome?step=2") == "/welcome?step=2"
    assert safe_redirect("https://app.example.com/home") == "https://app.example.com/home"
    assert safe_redirect("https://example.com") == "https://example.com"


def test_safe_redirect_refuses_other_targets():
    for url in (
        "https://evil.example/x",
        "//evil.example",
        "/\\evil.example",
        "http://example.com/",
        "javascript:alert(1)",
        "https://example.com@evil.example/",
        "welcome",
        "",
        "/ok\r\nSet-Cookie: x=1",
        "/" + "a" * 600,
    ):
        assert safe_redirect(url) == "/account", url


def test_complete(verifier):
    code = verifier.start(EMAIL, NOW)
    with pytest.raises(PermissionError):
        verifier.complete(EMAIL, wrong(code), "/next", NOW)
    assert verifier.complete(EMAIL, code, "https://evil.example/x", NOW) == "/account"
    assert verifier.is_verified(EMAIL)


def test_complete_keeps_safe_next(verifier):
    code = verifier.start(EMAIL, NOW)
    assert verifier.complete(EMAIL, code, "/onboarding", NOW) == "/onboarding"


def test_render_email_escapes_name():
    body = render_email("<script>alert(1)</script>", "012345", 15)
    assert "<script>" not in body
    assert "Hello &lt;script&gt;alert(1)&lt;/script&gt;," in body
    assert "<strong>012345</strong>" in body and "15 minutes" in body
    assert "&quot;&gt;&lt;img" in render_email('"><img src=x onerror=alert(1)>', "1", 5)
