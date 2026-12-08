import pytest

from subject import (
    LogFile,
    RetentionPolicy,
    age_seconds,
    bytes_per_day,
    newest_first,
    parse_duration,
    policy_from_settings,
)

DAY = 86_400


def test_parse_duration_units():
    assert parse_duration("90s") == 90
    assert parse_duration("15m") == 900
    assert parse_duration("12h") == 43_200
    assert parse_duration("7d") == 604_800
    assert parse_duration("2w") == 1_209_600


def test_parse_duration_case_and_space():
    assert parse_duration("  3D ") == 3 * DAY
    assert parse_duration("1H") == 3600


@pytest.mark.parametrize("bad", ["", "d", "5", "5x", "0d", "-1d", "1.5h", "ad"])
def test_parse_duration_rejects(bad):
    with pytest.raises(ValueError):
        parse_duration(bad)


def test_age_seconds_basic_and_zero():
    log = LogFile("a.log", 1000)
    assert age_seconds(log, 1500) == 500
    assert age_seconds(log, 1000) == 0


def test_age_seconds_future_raises():
    with pytest.raises(ValueError):
        age_seconds(LogFile("a.log", 1001), 1000)


def test_newest_first_orders_and_breaks_ties_by_name():
    logs = [LogFile("b", 10), LogFile("c", 30), LogFile("a", 10), LogFile("d", 20)]
    assert [log.name for log in newest_first(logs)] == ["c", "d", "a", "b"]
    assert [log.name for log in logs] == ["b", "c", "a", "d"]


def test_policy_rejects_negative_limits():
    with pytest.raises(ValueError):
        RetentionPolicy(max_age_seconds=-1)
    with pytest.raises(ValueError):
        RetentionPolicy(max_count=-1)
    assert RetentionPolicy(max_age_seconds=0, max_count=0).max_count == 0


def test_is_expired_boundary():
    policy = RetentionPolicy(max_age_seconds=100)
    assert policy.is_expired(LogFile("x", 0), 100) is False
    assert policy.is_expired(LogFile("x", 0), 101) is True
    assert policy.is_expired(LogFile("x", 0), 99) is False


def test_is_expired_without_limit_or_protected():
    assert RetentionPolicy().is_expired(LogFile("x", 0), 10**9) is False
    policy = RetentionPolicy(max_age_seconds=10, protected=frozenset({"x"}))
    assert policy.is_expired(LogFile("x", 0), 1000) is False
    assert policy.is_expired(LogFile("y", 0), 1000) is True


def test_plan_by_count_keeps_newest():
    logs = [LogFile("a", 1), LogFile("b", 2), LogFile("c", 3), LogFile("d", 4)]
    keep, delete = RetentionPolicy(max_count=2).plan(logs, 10)
    assert keep == ["d", "c"]
    assert delete == ["b", "a"]


def test_plan_count_exactly_matches():
    logs = [LogFile("a", 1), LogFile("b", 2)]
    keep, delete = RetentionPolicy(max_count=2).plan(logs, 10)
    assert keep == ["b", "a"]
    assert delete == []


def test_plan_count_zero_deletes_all_unprotected():
    logs = [LogFile("a", 1), LogFile("b", 2)]
    keep, delete = RetentionPolicy(max_count=0, protected=frozenset({"a"})).plan(logs, 10)
    assert keep == ["a"]
    assert delete == ["b"]


def test_plan_expired_do_not_use_count_slots():
    logs = [LogFile("new", 95), LogFile("old", 10), LogFile("mid", 60)]
    policy = RetentionPolicy(max_age_seconds=50, max_count=2)
    keep, delete = policy.plan(logs, 100)
    assert keep == ["new", "mid"]
    assert delete == ["old"]


def test_plan_protected_not_counted():
    logs = [LogFile("p", 100), LogFile("a", 90), LogFile("b", 80), LogFile("c", 70)]
    policy = RetentionPolicy(max_count=2, protected=frozenset({"p"}))
    keep, delete = policy.plan(logs, 200)
    assert keep == ["p", "a", "b"]
    assert delete == ["c"]


def test_plan_duplicate_names_raise():
    with pytest.raises(ValueError):
        RetentionPolicy().plan([LogFile("a", 1), LogFile("a", 2)], 10)


def test_plan_empty():
    assert RetentionPolicy(max_count=3).plan([], 0) == ([], [])


def test_reclaimed_bytes():
    logs = [LogFile("a", 1, 100), LogFile("b", 2, 250), LogFile("c", 3, 7)]
    assert RetentionPolicy(max_count=1).reclaimed_bytes(logs, 10) == 350
    assert RetentionPolicy(max_count=5).reclaimed_bytes(logs, 10) == 0


def test_policy_from_settings_full():
    policy = policy_from_settings({"max_age": "2d", "max_count": "5", "protected": " a.log, ,b.log "})
    assert policy.max_age_seconds == 2 * DAY
    assert policy.max_count == 5
    assert policy.protected == frozenset({"a.log", "b.log"})


def test_policy_from_settings_empty_disables():
    policy = policy_from_settings({})
    assert policy.max_age_seconds is None
    assert policy.max_count is None
    assert policy.protected == frozenset()


def test_policy_from_settings_errors():
    with pytest.raises(KeyError):
        policy_from_settings({"max_size": "1"})
    with pytest.raises(ValueError):
        policy_from_settings({"max_count": "many"})


def test_policies_do_not_share_protected():
    first = RetentionPolicy()
    second = RetentionPolicy(protected=frozenset({"x"}))
    assert first.protected == frozenset()
    assert second.protected == frozenset({"x"})


def test_bytes_per_day():
    logs = [LogFile("a", DAY - 1, 5), LogFile("b", DAY, 7), LogFile("c", 2 * DAY + 3, 11), LogFile("d", DAY + 9, 1)]
    assert bytes_per_day(logs) == [(0, 5), (1, 8), (2, 11)]
    assert bytes_per_day([]) == []
