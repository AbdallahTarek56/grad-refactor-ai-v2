import pytest

from subject import Version, compare, latest, parse_version, satisfies


def v(text):
    return parse_version(text)


def test_parse_full():
    version = v(" v1.22.3-rc.1+build.7 ")
    assert version == Version(1, 22, 3, ("rc", "1"), "build.7")
    assert str(version) == "1.22.3-rc.1+build.7"


def test_parse_plain_and_upper_v():
    assert v("V0.0.0") == Version(0, 0, 0)
    assert str(v("10.2.0")) == "10.2.0"


@pytest.mark.parametrize("bad", ["1.2", "1.2.3.4", "01.2.3", "1.02.3", "1.2.x", "1.2.3-", "1.2.3-a..b", ""])
def test_parse_rejects(bad):
    with pytest.raises(ValueError):
        parse_version(bad)


def test_compare_numeric_not_text():
    assert compare(v("1.10.0"), v("1.9.0")) == 1
    assert compare(v("1.9.0"), v("1.10.0")) == -1
    assert compare(v("2.0.0"), v("1.99.99")) == 1
    assert compare(v("1.2.4"), v("1.2.3")) == 1


def test_compare_equal_ignores_build():
    assert compare(v("1.2.3+a"), v("1.2.3+b")) == 0
    assert compare(v("1.2.3"), v("1.2.3")) == 0


def test_prerelease_before_release():
    assert compare(v("1.0.0-alpha"), v("1.0.0")) == -1
    assert compare(v("1.0.0"), v("1.0.0-alpha")) == 1


def test_prerelease_identifier_rules():
    ordered = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
               "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0"]
    shuffled = [ordered[i] for i in (7, 3, 0, 5, 1, 6, 4, 2)]
    assert [str(x) for x in sorted(v(t) for t in shuffled)] == ordered


def test_prerelease_case_sensitive():
    assert compare(v("1.0.0-B"), v("1.0.0-a")) == -1
    assert compare(v("1.0.0-a"), v("1.0.0-a")) == 0


def test_lt_le_operators():
    assert v("1.0.0") < v("1.0.1")
    assert not v("1.0.1") < v("1.0.1")
    assert v("1.0.1") <= v("1.0.1")


def test_bump():
    base = v("1.2.3")
    assert base.bump("major") == Version(2, 0, 0)
    assert base.bump("minor") == Version(1, 3, 0)
    assert base.bump("patch") == Version(1, 2, 4)
    assert v("1.2.3-rc.1+b").bump("patch") == Version(1, 2, 3)
    assert v("1.2.3-rc.1").bump("minor") == Version(1, 3, 0)
    with pytest.raises(ValueError):
        base.bump("build")


def test_satisfies_comparisons():
    version = v("1.4.0")
    assert satisfies(version, ">=1.4.0")
    assert not satisfies(version, ">1.4.0")
    assert satisfies(version, "<=1.4.0")
    assert not satisfies(version, "<1.4.0")
    assert satisfies(version, "<1.4.1")
    assert satisfies(version, "=1.4.0")
    assert satisfies(version, "1.4.0")
    assert not satisfies(version, "1.4.1")
    assert satisfies(version, ">1.3.9")


def test_satisfies_tilde():
    assert satisfies(v("1.2.3"), "~1.2.3")
    assert satisfies(v("1.2.9"), "~1.2.3")
    assert not satisfies(v("1.3.0"), "~1.2.3")
    assert not satisfies(v("1.2.2"), "~1.2.3")


def test_satisfies_caret():
    assert satisfies(v("1.9.9"), "^1.2.3")
    assert not satisfies(v("2.0.0"), "^1.2.3")
    assert not satisfies(v("1.2.2"), "^1.2.3")
    assert satisfies(v("0.2.9"), "^0.2.3")
    assert not satisfies(v("0.3.0"), "^0.2.3")
    assert satisfies(v("0.0.3"), "^0.0.3")
    assert not satisfies(v("0.0.4"), "^0.0.3")


def test_satisfies_bad_constraint():
    with pytest.raises(ValueError):
        satisfies(v("1.0.0"), ">=one")


def test_latest_basic():
    assert latest(["1.2.0", "v1.10.0", "1.9.5"]) == "v1.10.0"


def test_latest_prerelease_flag():
    versions = ["1.0.0", "1.1.0-rc.1"]
    assert latest(versions) == "1.0.0"
    assert latest(versions, include_prerelease=True) == "1.1.0-rc.1"


def test_latest_constraint_and_junk():
    versions = ["1.2.0", "garbage", "2.0.0", "1.5.1"]
    assert latest(versions, "^1.0.0") == "1.5.1"
    assert latest(versions, ">3.0.0") is None


def test_latest_empty_and_first_of_equals():
    assert latest([]) is None
    assert latest(["1.0.0+a", "1.0.0+b"]) == "1.0.0+a"
