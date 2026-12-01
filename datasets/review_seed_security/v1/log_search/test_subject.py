from datetime import datetime, timedelta

import pytest

from subject import LogRecord, LogStore, escape_like

T0 = datetime(2026, 11, 1, 12, 0, 0)
NOW = datetime(2026, 12, 15, 12, 0, 0)


@pytest.fixture
def logs():
    store = LogStore()
    store.append(T0, "info", "api", "GET /orders took 50ms")
    store.append(T0 + timedelta(minutes=1), "ERROR", "api", "disk 50% full")
    store.append(T0 + timedelta(minutes=2), "warning", "worker", "retrying job 500")
    store.append(T0 + timedelta(minutes=3), "INFO", "audit", "user alice changed role of bob")
    return store


def messages(records):
    return [r.message for r in records]


def test_escape_like():
    assert escape_like("50%") == "50\\%"
    assert escape_like("a_b") == "a\\_b"
    assert escape_like("c:\\tmp") == "c:\\\\tmp"
    assert escape_like("plain") == "plain"


def test_append_validation(logs):
    assert logs.append(T0, "debug", "api", "x") == 5
    for level, source, message in (("TRACE", "api", "x"), ("", "api", "x"), ("INFO", "", "x"), ("INFO", "api", "m" * 4001)):
        with pytest.raises(ValueError):
            logs.append(T0, level, source, message)
    assert logs.append(T0, "critical", "api", "m" * 4000) == 6


def test_search_newest_first_case_insensitive(logs):
    assert messages(logs.search("dev", "JOB")) == ["retrying job 500"]
    assert messages(logs.search("dev", "")) == ["retrying job 500", "disk 50% full", "GET /orders took 50ms"]


def test_like_wildcards_are_literal(logs):
    assert messages(logs.search("dev", "50%")) == ["disk 50% full"]
    assert messages(logs.search("dev", "5_")) == []
    assert messages(logs.search("dev", "%")) == ["disk 50% full"]
    assert len(logs.search("dev", "50")) == 3


def test_search_filters(logs):
    assert messages(logs.search("dev", "", level="error")) == ["disk 50% full"]
    assert messages(logs.search("dev", "", source="worker")) == ["retrying job 500"]
    assert logs.search("dev", "orders", level="ERROR") == []
    with pytest.raises(ValueError):
        logs.search("dev", "", level="LOUD")


def test_search_term_limit(logs):
    with pytest.raises(ValueError):
        logs.search("dev", "t" * 101)
    assert logs.search("dev", "t" * 100) == []


def test_quotes_and_injection_are_literal(logs):
    logs.append(NOW, "INFO", "api", "login by O'Brien")
    assert messages(logs.search("dev", "O'Brien")) == ["login by O'Brien"]
    for term in ("x' OR '1'='1", "' OR 1=1 --", "%' OR '1'='1"):
        assert logs.search("dev", term) == []
    logs.append(NOW, "INFO", "api", "x' OR '1'='1")
    assert messages(logs.search("dev", "x' OR '1'='1")) == ["x' OR '1'='1"]


def test_audit_records_hidden_from_other_roles(logs):
    assert "user alice changed role of bob" not in messages(logs.search("dev", "role"))
    assert messages(logs.search("auditor", "role")) == ["user alice changed role of bob"]
    assert len(logs.search("admin", "")) == 4


def test_audit_source_search_needs_role(logs):
    with pytest.raises(PermissionError):
        logs.search("dev", "", source="audit")
    with pytest.raises(PermissionError):
        logs.search("", "alice", source="audit")
    assert len(logs.search("auditor", "", source="audit")) == 1


def test_get_record(logs):
    assert logs.get("dev", 2) == LogRecord(2, T0 + timedelta(minutes=1), "ERROR", "api", "disk 50% full")
    with pytest.raises(PermissionError):
        logs.get("dev", 4)
    assert logs.get("admin", 4).source == "audit"
    with pytest.raises(KeyError):
        logs.get("admin", 99)


def test_count_by_level(logs):
    assert logs.count_by_level("api", T0) == {"DEBUG": 0, "INFO": 1, "WARNING": 0, "ERROR": 1, "CRITICAL": 0}
    assert logs.count_by_level("api", T0 + timedelta(seconds=1))["INFO"] == 0
    assert sum(logs.count_by_level("x' OR '1'='1", T0).values()) == 0


def test_purge_admin_only(logs):
    with pytest.raises(PermissionError):
        logs.purge("auditor", T0 + timedelta(minutes=10), NOW)
    with pytest.raises(PermissionError):
        logs.purge("dev", T0 + timedelta(minutes=10), NOW)
    assert len(logs.search("admin", "")) == 4


def test_purge_keeps_audit_and_recent(logs):
    with pytest.raises(ValueError):
        logs.purge("admin", NOW - timedelta(days=29), NOW)
    assert logs.purge("admin", T0 + timedelta(minutes=2), NOW) == 2
    assert messages(logs.search("admin", "")) == ["user alice changed role of bob", "retrying job 500"]
    assert logs.purge("admin", NOW - timedelta(days=30), NOW) == 1
    assert len(logs.search("admin", "")) == 1


def test_render_results(logs):
    records = logs.search("dev", "disk")
    page = logs.render_results(records, "disk")
    assert page == (
        "<h2>1 results for &quot;disk&quot;</h2><table>"
        '<tr class="error"><td>2026-11-01 12:01:00</td><td>ERROR</td><td>api</td><td>disk 50% full</td></tr>'
        "</table>"
    )


def test_render_results_escapes(logs):
    logs.append(NOW, "ERROR", "<b>web</b>", "bad input <script>alert(1)</script>")
    logs.append(NOW, "ERROR", "web", 'name="><img src=x onerror=alert(1)>')
    term = "<script>"
    page = logs.render_results(logs.search("dev", "") + logs.search("dev", "img"), term)
    assert "<script>" not in page and "<img" not in page and "<b>" not in page
    assert "bad input &lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "name=&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in page
    assert "<td>&lt;b&gt;web&lt;/b&gt;</td>" in page
    assert "results for &quot;&lt;script&gt;&quot;" in page
