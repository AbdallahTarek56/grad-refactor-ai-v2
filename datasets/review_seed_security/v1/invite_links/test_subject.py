from datetime import datetime, timedelta

import pytest

from subject import InviteService, normalize_email, safe_redirect

NOW = datetime(2026, 12, 1, 10, 0)
KEY = b"0123456789abcdef-server-key"


@pytest.fixture
def svc():
    s = InviteService(KEY)
    s.create_team("core", "Olga@Example.com")
    s.teams["core"].members["ada@example.com"] = "admin"
    s.teams["core"].members["mo@example.com"] = "member"
    return s


@pytest.mark.parametrize("url", [
    "https://evil.example/x",
    "//evil.example",
    "//evil.example/teams",
    "http://app.example.com/x",
    "javascript:alert(1)",
    "https://app.example.com@evil.example/",
    "/\\evil.example",
    "dashboard",
    "https:/evil.example",
    "",
])
def test_unsafe_redirects_go_to_default(url):
    assert safe_redirect(url) == "/teams"


@pytest.mark.parametrize("url", [
    "/dashboard",
    "/teams/core?tab=members#top",
    "https://app.example.com/welcome",
    "https://teams.example.com/",
])
def test_safe_redirects_are_kept(url):
    assert safe_redirect(url) == url


def test_normalize_email():
    assert normalize_email(" Ana@Example.COM") == "ana@example.com"
    for bad in ("", "ana", "@x.com", "ana@"):
        with pytest.raises(ValueError):
            normalize_email(bad)


def test_short_secret_key_is_refused():
    with pytest.raises(ValueError):
        InviteService(b"short")


def test_create_team(svc):
    assert svc.teams["core"].members["olga@example.com"] == "owner"
    with pytest.raises(ValueError):
        svc.create_team("core", "x@example.com")
    with pytest.raises(ValueError):
        svc.create_team(" ", "x@example.com")


def test_invite_token_shape_and_randomness(svc):
    tokens = {svc.invite("core", "olga@example.com", f"u{i}@example.com", "member", NOW) for i in range(20)}
    assert len(tokens) == 20
    ids = {t.split(".")[0] for t in tokens}
    assert len(ids) == 20
    for token in tokens:
        invite_id, signature = token.split(".")
        assert len(invite_id) == 16
        assert len(signature) == 32 and set(signature) <= set("0123456789abcdef")


def test_accept_adds_member_and_redirects(svc):
    token = svc.invite("core", "ada@example.com", "New@Example.com", "member", NOW)
    assert svc.accept(token, "new@example.com", NOW, "/teams/core") == "/teams/core"
    assert svc.teams["core"].members["new@example.com"] == "member"
    assert svc.pending("core", NOW) == []


def test_accept_with_evil_next_goes_to_default(svc):
    token = svc.invite("core", "ada@example.com", "new@example.com", "member", NOW)
    assert svc.accept(token, "new@example.com", NOW, "https://evil.example/phish") == "/teams"


def test_forged_signature_is_refused(svc):
    token = svc.invite("core", "ada@example.com", "new@example.com", "member", NOW)
    invite_id, signature = token.split(".")
    forged = signature[:-1] + ("0" if signature[-1] != "0" else "1")
    for bad in (f"{invite_id}.{forged}", invite_id, f"{invite_id}.", "nope.nope"):
        with pytest.raises(ValueError):
            svc.accept(bad, "new@example.com", NOW)
    other = InviteService(b"another-key-of-16-bytes")
    other.teams = svc.teams
    other.invites = svc.invites
    with pytest.raises(ValueError):
        other.accept(token, "new@example.com", NOW)
    assert "new@example.com" not in svc.teams["core"].members


def test_wrong_email_cannot_accept(svc):
    token = svc.invite("core", "ada@example.com", "new@example.com", "member", NOW)
    with pytest.raises(PermissionError):
        svc.accept(token, "eve@example.com", NOW)
    assert "eve@example.com" not in svc.teams["core"].members
    assert svc.accept(token, "NEW@example.com", NOW) == "/teams"


def test_invite_is_single_use(svc):
    token = svc.invite("core", "ada@example.com", "new@example.com", "member", NOW)
    svc.accept(token, "new@example.com", NOW)
    with pytest.raises(ValueError):
        svc.accept(token, "new@example.com", NOW)


def test_expiry_is_inclusive(svc):
    t1 = svc.invite("core", "ada@example.com", "a@example.com", "member", NOW)
    t2 = svc.invite("core", "ada@example.com", "b@example.com", "member", NOW)
    with pytest.raises(ValueError):
        svc.accept(t1, "a@example.com", NOW + timedelta(hours=72, seconds=1))
    assert svc.accept(t2, "b@example.com", NOW + timedelta(hours=72)) == "/teams"


def test_members_and_outsiders_cannot_invite(svc):
    with pytest.raises(PermissionError):
        svc.invite("core", "mo@example.com", "x@example.com", "member", NOW)
    with pytest.raises(PermissionError):
        svc.invite("core", "stranger@example.com", "x@example.com", "member", NOW)
    with pytest.raises(KeyError):
        svc.invite("nope", "olga@example.com", "x@example.com", "member", NOW)
    assert svc.invites == {}


def test_only_owner_invites_admins(svc):
    with pytest.raises(PermissionError):
        svc.invite("core", "ada@example.com", "x@example.com", "admin", NOW)
    token = svc.invite("core", "olga@example.com", "x@example.com", "admin", NOW)
    svc.accept(token, "x@example.com", NOW)
    assert svc.teams["core"].members["x@example.com"] == "admin"
    with pytest.raises(ValueError):
        svc.invite("core", "olga@example.com", "y@example.com", "owner", NOW)


def test_cannot_invite_existing_member(svc):
    with pytest.raises(ValueError):
        svc.invite("core", "olga@example.com", "MO@example.com", "member", NOW)


def test_pending_limit_ignores_expired(svc):
    for i in range(20):
        svc.invite("core", "olga@example.com", f"u{i}@example.com", "member", NOW)
    with pytest.raises(ValueError):
        svc.invite("core", "olga@example.com", "late@example.com", "member", NOW)
    later = NOW + timedelta(hours=73)
    assert svc.pending("core", later) == []
    assert svc.invite("core", "olga@example.com", "late@example.com", "member", later)


def test_revoke(svc):
    token = svc.invite("core", "ada@example.com", "new@example.com", "member", NOW)
    invite_id = token.split(".")[0]
    with pytest.raises(PermissionError):
        svc.revoke("core", "mo@example.com", invite_id)
    assert len(svc.pending("core", NOW)) == 1
    svc.create_team("side", "mo@example.com")
    with pytest.raises(KeyError):
        svc.revoke("side", "mo@example.com", invite_id)
    svc.revoke("core", "olga@example.com", invite_id)
    with pytest.raises(ValueError):
        svc.accept(token, "new@example.com", NOW)
