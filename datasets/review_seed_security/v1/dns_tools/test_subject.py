from types import SimpleNamespace

import pytest

from subject import Check, Diagnostics, command_line, validate_host


class FakeRunner:
    def __init__(self, stdout="93.184.216.34\n"):
        self.calls = []
        self.stdout = stdout

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        return SimpleNamespace(args=args, stdout=self.stdout, returncode=0)


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def desk(runner):
    return Diagnostics(netops=("noor",), runner=runner)


def test_validate_host_normalises():
    assert validate_host("Example.COM.") == "example.com"
    assert validate_host("mail-01.corp.example") == "mail-01.corp.example"
    assert validate_host("10.0.0.1") == "10.0.0.1"
    assert validate_host("2001:DB8::1") == "2001:db8::1"


@pytest.mark.parametrize(
    "host",
    ["", "-oProxyCommand=x", "a; rm -rf ~", "$(reboot)", "host name", "bad-.example", "a..b", "x" * 64 + ".com", "a" * 254],
)
def test_validate_host_rejects(host):
    with pytest.raises(ValueError):
        validate_host(host)


def test_dig_argument_list(desk, runner):
    check = desk.dig("ali", "Example.com", "mx")
    args, kwargs = runner.calls[0]
    assert args == ["dig", "+short", "example.com", "MX"]
    assert kwargs["timeout"] == 30
    assert "shell" not in kwargs
    assert check == Check("ali", "dig", "example.com", "93.184.216.34\n")


def test_dig_record_type_allow_list(desk, runner):
    with pytest.raises(ValueError):
        desk.dig("ali", "example.com", "AXFR")
    with pytest.raises(ValueError):
        desk.dig("ali", "example.com", "A @evil.example")
    assert runner.calls == []


def test_injection_never_reaches_runner(desk, runner):
    for host in ("example.com; cat /etc/passwd", "example.com && reboot", "`id`"):
        with pytest.raises(ValueError):
            desk.ping("ali", host)
    assert runner.calls == []


def test_ping_argument_list_and_limits(desk, runner):
    desk.ping("ali", "10.0.0.1", count=3)
    assert runner.calls[0][0] == ["ping", "-c", "3", "10.0.0.1"]
    with pytest.raises(ValueError):
        desk.ping("ali", "10.0.0.1", count=0)
    with pytest.raises(ValueError):
        desk.ping("ali", "10.0.0.1", count=11)
    assert len(runner.calls) == 1


def test_traceroute_for_netops(desk, runner):
    desk.traceroute("noor", "example.com", max_hops=12)
    assert runner.calls[0][0] == ["traceroute", "-m", "12", "example.com"]
    with pytest.raises(ValueError):
        desk.traceroute("noor", "example.com", max_hops=31)


def test_traceroute_refused_for_others(desk, runner):
    with pytest.raises(PermissionError):
        desk.traceroute("ali", "example.com")
    assert runner.calls == []
    assert desk.audit == []


def test_audit_log_is_shell_quoted(desk):
    desk.dig("ali", "example.com", "TXT")
    desk.ping("noor", "10.0.0.1", 2)
    assert desk.audit == [("ali", "dig +short example.com TXT"), ("noor", "ping -c 2 10.0.0.1")]


def test_command_line_quotes_like_shlex():
    assert command_line(["dig", "a b", "x; rm -rf ~", "$(id)"]) == "dig 'a b' 'x; rm -rf ~' '$(id)'"
    assert command_line(["ping", "it's"]) == "ping 'it'\"'\"'s'"


def test_run_uses_allowed_tools_only(desk, runner):
    assert desk.run("ali", "ping", "example.com").tool == "ping"
    assert runner.calls[0][0] == ["ping", "-c", "4", "example.com"]
    for tool in ("nmap", "__init__", "_record", "rm"):
        with pytest.raises(ValueError):
            desk.run("ali", tool, "example.com")
    assert len(runner.calls) == 1


def test_run_batch(desk, runner):
    checks = desk.run_batch("noor", '[{"tool": "dig", "host": "example.com"}, {"tool": "traceroute", "host": "10.0.0.9"}]')
    assert [c.tool for c in checks] == ["dig", "traceroute"]
    assert [call[0][0] for call in runner.calls] == ["dig", "traceroute"]


@pytest.mark.parametrize("payload", ["__import__('os').getcwd()", "().__class__", "[{'tool': 'dig'}]", ""])
def test_run_batch_rejects_non_json(desk, runner, payload):
    with pytest.raises(ValueError):
        desk.run_batch("ali", payload)
    assert runner.calls == []


def test_run_batch_checks_every_entry_first(desk, runner):
    with pytest.raises(ValueError):
        desk.run_batch("ali", '[{"tool": "ping", "host": "example.com"}, {"tool": "ping", "host": "-f"}]')
    with pytest.raises(ValueError):
        desk.run_batch("ali", '[{"tool": "ping", "host": "example.com"}, {"tool": "nc", "host": "example.com"}]')
    with pytest.raises(ValueError):
        desk.run_batch("ali", '{"tool": "ping", "host": "example.com"}')
    with pytest.raises(ValueError):
        desk.run_batch("ali", '[{"tool": "ping", "host": 5}]')
    assert runner.calls == []


def test_run_batch_size_limit(desk, runner):
    entry = '{"tool": "ping", "host": "example.com"}'
    with pytest.raises(ValueError):
        desk.run_batch("ali", "[" + ",".join([entry] * 21) + "]")
    assert len(desk.run_batch("ali", "[" + ",".join([entry] * 20) + "]")) == 20


def test_run_batch_traceroute_permission(desk, runner):
    with pytest.raises(PermissionError):
        desk.run_batch("ali", '[{"tool": "ping", "host": "example.com"}, {"tool": "traceroute", "host": "example.com"}]')
    assert runner.calls == []
