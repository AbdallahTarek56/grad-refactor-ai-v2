import json
from datetime import datetime, timedelta

import pytest

from subject import MirrorManager, check_remote, parse_config

T0 = datetime(2026, 12, 1, 8, 0)
URL = "https://github.com/acme/widgets.git"


class FakeRunner:
    def __init__(self, head="abc123\n"):
        self.calls = []
        self.head = head

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        return type("Result", (), {"stdout": self.head, "returncode": 0})()

    def commands(self):
        return [args for args, _ in self.calls]


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def mgr(tmp_path, runner):
    m = MirrorManager(tmp_path, runner)
    m.add("widgets", URL)
    return m


def test_check_remote_allows_known_hosts():
    assert check_remote(URL) == URL
    assert check_remote("ssh://git@gitlab.com/team/app.git") == "ssh://git@gitlab.com/team/app.git"
    assert check_remote("https://git.example.org/x/y.git")


def test_check_remote_rejects_other_hosts_and_schemes():
    for url in (
        "https://evil.example/acme/widgets.git",
        "https://github.com.evil.example/a.git",
        "https://github.com@evil.example/a.git",
        "http://github.com/acme/widgets.git",
        "file:///etc/passwd.git",
        "ext::sh -c touch% /tmp/pwned.git",
        "//github.com/acme/widgets.git",
        "https://github.com/acme/widgets",
        "https://github.com/.git",
    ):
        with pytest.raises(ValueError):
            check_remote(url)


def test_add_resolves_folder_inside_root(mgr, tmp_path):
    assert mgr.mirrors["widgets"].path == tmp_path.resolve() / "widgets"
    assert mgr.add("team/app", "https://gitlab.com/team/app.git").path == tmp_path.resolve() / "team" / "app"


def test_add_rejects_names_outside_root(mgr, tmp_path):
    for name in ("../escape", "sub/../../x", str(tmp_path.parent / "abs"), ".", "a/.."):
        with pytest.raises(ValueError):
            mgr.add(name, URL)
    assert list(mgr.mirrors) == ["widgets"]


def test_add_name_rules(mgr):
    with pytest.raises(ValueError):
        mgr.add("", URL)
    with pytest.raises(ValueError):
        mgr.add("n" * 65, URL)
    with pytest.raises(ValueError):
        mgr.add("widgets", URL)
    assert mgr.add("n" * 64, URL).name == "n" * 64


def test_clone_runs_git_with_argument_list(mgr, runner, tmp_path):
    mirror = mgr.clone("widgets", T0)
    path = str(tmp_path.resolve() / "widgets")
    assert runner.commands() == [
        ["git", "clone", "--mirror", "--", URL, path],
        ["git", "-C", path, "rev-parse", "HEAD"],
    ]
    assert runner.calls[0][1] == {"check": True}
    assert mirror.cloned and mirror.head == "abc123" and mirror.last_synced == T0


def test_hostile_name_stays_one_argument(mgr, runner, tmp_path):
    mgr.add("a; rm -rf ~", "https://github.com/acme/other.git")
    mgr.clone("a; rm -rf ~", T0)
    clone = runner.commands()[0]
    assert len(clone) == 6
    assert clone[-1] == str(tmp_path.resolve() / "a; rm -rf ~")


def test_clone_twice_and_unknown(mgr):
    mgr.clone("widgets", T0)
    with pytest.raises(ValueError):
        mgr.clone("widgets", T0)
    with pytest.raises(KeyError):
        mgr.clone("nope", T0)


def test_sync_requires_clone_and_respects_gap(mgr, runner, tmp_path):
    with pytest.raises(ValueError):
        mgr.sync("widgets", T0)
    mgr.clone("widgets", T0)
    assert mgr.sync("widgets", T0 + timedelta(minutes=9)) is False
    assert len(runner.calls) == 2
    assert mgr.sync("widgets", T0 + timedelta(minutes=10)) is True
    path = str(tmp_path.resolve() / "widgets")
    assert runner.commands()[2] == ["git", "-C", path, "remote", "update", "--prune"]
    assert mgr.mirrors["widgets"].last_synced == T0 + timedelta(minutes=10)


def test_set_remote(mgr, runner, tmp_path):
    with pytest.raises(ValueError):
        mgr.set_remote("widgets", "https://evil.example/x.git")
    mgr.set_remote("widgets", "https://gitlab.com/acme/widgets.git")
    assert runner.calls == []
    mgr.clone("widgets", T0)
    mgr.set_remote("widgets", URL)
    path = str(tmp_path.resolve() / "widgets")
    assert runner.commands()[-1] == ["git", "-C", path, "remote", "set-url", "origin", "--", URL]
    assert mgr.mirrors["widgets"].url == URL


def test_due(mgr):
    mgr.add("zeta", "https://github.com/acme/zeta.git")
    mgr.add("alpha", "https://github.com/acme/alpha.git")
    assert mgr.due(T0) == []
    mgr.clone("zeta", T0)
    mgr.clone("alpha", T0 + timedelta(minutes=5))
    assert mgr.due(T0 + timedelta(minutes=10)) == ["zeta"]
    assert mgr.due(T0 + timedelta(minutes=15)) == ["alpha", "zeta"]


def test_parse_config():
    text = json.dumps({"mirrors": [{"name": "a", "url": URL}, {"name": "b", "url": "x"}]})
    assert parse_config(text) == [("a", URL), ("b", "x")]


def test_parse_config_rejects_code_and_bad_shapes():
    for text in (
        "__import__('os').getcwd()",
        "().__class__",
        "[1, 2]",
        '{"mirrors": {"a": 1}}',
        '{"mirrors": [{"name": "a"}]}',
        '{"mirrors": [{"name": 1, "url": "x"}]}',
        "",
    ):
        with pytest.raises(ValueError):
            parse_config(text)


def test_parse_config_size_limit():
    big = json.dumps({"mirrors": [], "pad": "x" * 64_000})
    with pytest.raises(ValueError):
        parse_config(big)


def test_load_config_checks_every_remote(tmp_path, runner):
    m = MirrorManager(tmp_path, runner)
    good = {"mirrors": [{"name": "a", "url": URL}, {"name": "b", "url": "ssh://git@gitlab.com/t/b.git"}]}
    assert m.load_config(json.dumps(good)) == ["a", "b"]
    bad = {"mirrors": [{"name": "c", "url": "https://evil.example/c.git"}]}
    with pytest.raises(ValueError):
        m.load_config(json.dumps(bad))
    escape = {"mirrors": [{"name": "../../d", "url": URL}]}
    with pytest.raises(ValueError):
        m.load_config(json.dumps(escape))
    assert list(m.mirrors) == ["a", "b"]
    assert runner.calls == []
