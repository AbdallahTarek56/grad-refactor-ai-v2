import pytest

import subject
from subject import Link, Shortener, check_alias, check_target, new_code, render_preview

ALPHABET = set("23456789abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ")


@pytest.fixture
def short():
    return Shortener()


def test_new_code_length_alphabet_and_uniqueness():
    codes = {new_code() for _ in range(500)}
    assert len(codes) == 500
    for code in codes:
        assert len(code) == 7 and set(code) <= ALPHABET


def test_check_target_accepts_web_urls():
    assert check_target(" https://example.org/a?b=1 ") == "https://example.org/a?b=1"
    assert check_target("http://news.example.com") == "http://news.example.com"


def test_check_target_rejects_bad_schemes_and_hosts():
    for url in (
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://example.org/x",
        "https://",
        "//example.org/x",
        "http://localhost:8000/admin",
        "http://LOCALHOST/admin",
        "http://169.254.169.254/latest/meta-data",
        "https://sho.rt./abc",
        "https://example.org/" + "a" * 2048,
    ):
        with pytest.raises(ValueError):
            check_target(url)


def test_check_alias():
    assert check_alias("spring-sale") == "spring-sale"
    for bad in ("abc", "a" * 33, "has space", "../etc", "café", "x' OR '1'='1"):
        with pytest.raises(ValueError):
            check_alias(bad)


def test_shorten_and_resolve_counts_visits(short):
    code = short.shorten("ann", "https://example.org/page")
    assert short.resolve(code) == "https://example.org/page"
    assert short.resolve(code) == "https://example.org/page"
    assert short.get(code) == Link(code, "https://example.org/page", "ann", 2)


def test_shorten_with_alias(short):
    assert short.shorten("ann", "https://example.org", alias="docs") == "docs"
    with pytest.raises(ValueError):
        short.shorten("bob", "https://evil.example", alias="docs")
    assert short.get("docs").owner == "ann"


def test_shorten_validation(short):
    with pytest.raises(ValueError):
        short.shorten("", "https://example.org")
    with pytest.raises(ValueError):
        short.shorten("ann", "javascript:alert(1)")
    with pytest.raises(ValueError):
        short.shorten("ann", "https://example.org", alias="no")
    assert short.links_of("ann") == []


def test_shorten_retries_and_gives_up(short, monkeypatch):
    monkeypatch.setattr(subject, "new_code", lambda: "aaaaaaa")
    assert short.shorten("ann", "https://example.org") == "aaaaaaa"
    with pytest.raises(RuntimeError):
        short.shorten("ann", "https://example.org/2")


def test_link_limit(short):
    for i in range(500):
        short.shorten("ann", f"https://example.org/{i}")
    with pytest.raises(ValueError):
        short.shorten("ann", "https://example.org/extra")
    short.shorten("bob", "https://example.org/extra")


def test_quoted_values_round_trip(short):
    code = short.shorten("O'Brien", "https://example.org/?q=x' OR '1'='1")
    link = short.get(code)
    assert (link.owner, link.target) == ("O'Brien", "https://example.org/?q=x' OR '1'='1")
    assert [l.code for l in short.links_of("O'Brien")] == [code]


def test_injection_lookups_find_nothing(short):
    short.shorten("ann", "https://example.org")
    with pytest.raises(KeyError):
        short.resolve("x' OR '1'='1")
    with pytest.raises(KeyError):
        short.get("' OR 1=1 --")
    assert short.links_of("' OR 1=1 --") == []


def test_retarget_by_owner(short):
    code = short.shorten("ann", "https://example.org/old")
    short.retarget("ann", code, "https://example.org/new")
    assert short.resolve(code) == "https://example.org/new"
    with pytest.raises(ValueError):
        short.retarget("ann", code, "http://127.0.0.1/")
    assert short.get(code).target == "https://example.org/new"


def test_retarget_by_others_is_refused(short):
    code = short.shorten("ann", "https://example.org/old")
    with pytest.raises(PermissionError):
        short.retarget("mallory", code, "https://phish.example/login")
    assert short.get(code).target == "https://example.org/old"


def test_delete_owner_only(short):
    code = short.shorten("ann", "https://example.org")
    with pytest.raises(PermissionError):
        short.delete("bob", code)
    assert short.get(code).owner == "ann"
    short.delete("ann", code)
    with pytest.raises(KeyError):
        short.get(code)
    with pytest.raises(KeyError):
        short.delete("ann", code)


def test_links_of_order(short):
    a = short.shorten("ann", "https://example.org/a", alias="aaaa")
    b = short.shorten("ann", "https://example.org/b", alias="bbbb")
    short.resolve(b)
    assert [l.code for l in short.links_of("ann")] == [b, a]


def test_render_preview_escapes_target():
    link = Link("abc1234", 'https://example.org/"><script>alert(1)</script>', "ann", 0)
    out = render_preview(link)
    assert "<script>" not in out
    assert "&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert out.startswith("<h1>sho.rt/abc1234</h1>")
