import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from subject import SingleSignOn, parse_claims, safe_redirect

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
LATER = int((NOW + timedelta(hours=1)).timestamp())


class FakeProvider:
    def __init__(self):
        self.codes = []
        self.claims = {}
        self.raw = None

    def __call__(self, code):
        self.codes.append(code)
        return self.raw if self.raw is not None else json.dumps(self.claims)


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def sso(provider):
    return SingleSignOn("my-app", "https://app.example.com/sso/callback", provider)


def begin(sso, provider, next_url="/reports", **overrides):
    url = sso.start_login("browser-1", next_url, NOW)
    query = parse_qs(urlsplit(url).query)
    provider.claims = {
        "iss": "https://login.example.com", "aud": "my-app", "sub": "u-42",
        "email": "ana@example.com", "nonce": query["nonce"][0], "exp": LATER,
    }
    provider.claims.update(overrides)
    return query["state"][0]


@pytest.mark.parametrize("target", ["/reports", "/settings?tab=2#keys", "https://app.example.com/x", "//docs.example.com/guide"])
def test_safe_redirect_keeps_allowed_targets(target):
    assert safe_redirect(target) == target


@pytest.mark.parametrize("target", [
    "https://evil.example/x", "//evil.example", "http://app.example.com/x", "javascript:alert(1)",
    "/\\evil.example", "https://app.example.com@evil.example/", "app.example.com/x", "",
])
def test_safe_redirect_sends_others_to_default(target):
    assert safe_redirect(target) == "/dashboard"


def test_start_login_builds_authorize_url(sso):
    url = sso.start_login("browser-1", "/reports", NOW)
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://login.example.com/authorize"
    query = parse_qs(parts.query)
    assert query["client_id"] == ["my-app"]
    assert query["redirect_uri"] == ["https://app.example.com/sso/callback"]
    assert query["state"][0] == sso.pending["browser-1"].state


def test_states_and_nonces_are_random(sso):
    states, nonces = set(), set()
    for i in range(30):
        sso.start_login(f"b{i}", "/", NOW)
        states.add(sso.pending[f"b{i}"].state)
        nonces.add(sso.pending[f"b{i}"].nonce)
    assert len(states) == 30 and len(nonces) == 30
    assert all(len(s) == 43 for s in states)


def test_callback_logs_in_and_redirects(sso, provider):
    state = begin(sso, provider)
    session_id, target = sso.callback("browser-1", state, "code-1", NOW + timedelta(minutes=1))
    assert target == "/reports"
    assert provider.codes == ["code-1"]
    session = sso.session(session_id, NOW + timedelta(hours=11))
    assert (session.subject, session.email) == ("u-42", "ana@example.com")


def test_callback_redirect_to_evil_host_goes_to_default(sso, provider):
    state = begin(sso, provider, next_url="https://evil.example/phish")
    assert sso.callback("browser-1", state, "c", NOW)[1] == "/dashboard"


def test_wrong_state_is_refused_and_code_not_used(sso, provider):
    state = begin(sso, provider)
    with pytest.raises(PermissionError):
        sso.callback("browser-1", state[:-2] + "xx", "c", NOW)
    with pytest.raises(PermissionError):
        sso.callback("browser-2", state, "c", NOW)
    assert provider.codes == []
    assert sso.sessions == {}


def test_state_works_once(sso, provider):
    state = begin(sso, provider)
    sso.callback("browser-1", state, "c", NOW)
    with pytest.raises(PermissionError):
        sso.callback("browser-1", state, "c", NOW)


def test_state_expires(sso, provider):
    state = begin(sso, provider)
    with pytest.raises(PermissionError):
        sso.callback("browser-1", state, "c", NOW + timedelta(minutes=10))


def test_empty_code(sso, provider):
    state = begin(sso, provider)
    with pytest.raises(ValueError):
        sso.callback("browser-1", state, "", NOW)


@pytest.mark.parametrize("overrides, error", [
    ({"iss": "https://evil.example"}, ValueError),
    ({"aud": "other-app"}, ValueError),
    ({"nonce": "replayed"}, PermissionError),
    ({"exp": int(NOW.timestamp())}, PermissionError),
    ({"exp": "never"}, PermissionError),
])
def test_bad_claims_are_refused(sso, provider, overrides, error):
    state = begin(sso, provider, **overrides)
    with pytest.raises(error):
        sso.callback("browser-1", state, "c", NOW)
    assert sso.sessions == {}


def test_parse_claims_rejects_non_json():
    for text in ("__import__('os').getcwd()", "{'iss': 'x'}", "[1, 2]", '{"iss": "x"}', "x" * 9000):
        with pytest.raises(ValueError):
            parse_claims(text)


def test_bad_provider_response(sso, provider):
    state = begin(sso, provider)
    provider.raw = "().__class__"
    with pytest.raises(ValueError):
        sso.callback("browser-1", state, "c", NOW)


def test_session_expiry_and_logout(sso, provider):
    session_id, _ = sso.callback("browser-1", begin(sso, provider), "c", NOW)
    with pytest.raises(KeyError):
        sso.session(session_id, NOW + timedelta(hours=12))
    assert sso.logout(session_id) is True
    assert sso.logout(session_id) is False
    with pytest.raises(KeyError):
        sso.session(session_id, NOW)


def test_client_id_required(provider):
    with pytest.raises(ValueError):
        SingleSignOn("", "https://app.example.com/cb", provider)
