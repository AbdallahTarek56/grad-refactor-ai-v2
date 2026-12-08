import pytest

from subject import (
    Outcome,
    RetryError,
    RetryPolicy,
    apply_jitter,
    failing_then_ok,
    parse_retry_after,
)


def test_policy_validation():
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)
    with pytest.raises(ValueError):
        RetryPolicy(base_delay=-1)
    with pytest.raises(ValueError):
        RetryPolicy(max_delay=-1)
    with pytest.raises(ValueError):
        RetryPolicy(multiplier=0.5)
    assert RetryPolicy(max_attempts=1, multiplier=1).max_attempts == 1


def test_delay_for_growth():
    policy = RetryPolicy(base_delay=1, multiplier=3, max_delay=100)
    assert [policy.delay_for(n) for n in (1, 2, 3, 4)] == [1, 3, 9, 27]


def test_delay_for_cap():
    policy = RetryPolicy(base_delay=1, multiplier=2, max_delay=8)
    assert policy.delay_for(4) == 8
    assert policy.delay_for(5) == 8
    assert policy.delay_for(3) == 4


def test_delay_for_rejects_zero():
    with pytest.raises(ValueError):
        RetryPolicy().delay_for(0)


def test_schedule_and_total():
    policy = RetryPolicy(base_delay=0.5, multiplier=2, max_delay=3, max_attempts=5)
    assert policy.schedule() == [0.5, 1.0, 2.0, 3]
    assert policy.total_wait() == 6.5


def test_single_attempt_has_no_schedule():
    policy = RetryPolicy(max_attempts=1)
    assert policy.schedule() == []
    assert policy.total_wait() == 0.0


def test_should_retry():
    policy = RetryPolicy(max_attempts=3)
    assert policy.should_retry(TimeoutError(), 2) is True
    assert policy.should_retry(TimeoutError(), 3) is False
    assert policy.should_retry(ValueError(), 1) is False


def test_run_success_first_time():
    slept = []
    outcome = RetryPolicy().run(lambda: 5, slept.append)
    assert outcome == Outcome(5, 1, 0.0)
    assert slept == []


def test_run_retries_then_succeeds():
    slept = []
    policy = RetryPolicy(base_delay=1, multiplier=2, max_delay=10, max_attempts=4)
    func = failing_then_ok([TimeoutError(), ConnectionError()], "ok")
    outcome = policy.run(func, slept.append)
    assert outcome.value == "ok"
    assert outcome.attempts == 3
    assert outcome.waited == 3.0
    assert slept == [1, 2]


def test_run_succeeds_on_last_attempt():
    slept = []
    policy = RetryPolicy(base_delay=1, max_attempts=3)
    outcome = policy.run(failing_then_ok([TimeoutError(), TimeoutError()], 7), slept.append)
    assert outcome.attempts == 3
    assert slept == [1, 2]


def test_run_gives_up():
    slept = []
    policy = RetryPolicy(base_delay=1, max_attempts=3)
    errors = [TimeoutError("a"), TimeoutError("b"), TimeoutError("c")]
    with pytest.raises(RetryError) as info:
        policy.run(failing_then_ok(errors, 1), slept.append)
    assert info.value.attempts == 3
    assert str(info.value.last_error) == "c"
    assert slept == [1, 2]


def test_run_non_retryable_raises_immediately():
    slept = []
    with pytest.raises(KeyError):
        RetryPolicy().run(failing_then_ok([KeyError("k")], 1), slept.append)
    assert slept == []


def test_custom_retry_on():
    policy = RetryPolicy(base_delay=2, max_attempts=2, retry_on=(ValueError,))
    slept = []
    assert policy.run(failing_then_ok([ValueError()], "v"), slept.append).value == "v"
    assert slept == [2]
    with pytest.raises(TimeoutError):
        policy.run(failing_then_ok([TimeoutError()], "v"), slept.append)


def test_apply_jitter():
    assert apply_jitter(10, 0.2, lambda: 0.0) == 8.0
    assert apply_jitter(10, 0.2, lambda: 0.5) == 10.0
    assert apply_jitter(10, 0.5, lambda: 0.75) == 12.5
    assert apply_jitter(10, 0, lambda: 0.9) == 10.0
    assert apply_jitter(10, 1, lambda: 0.25) == 5.0


def test_apply_jitter_bad_fraction():
    with pytest.raises(ValueError):
        apply_jitter(10, 1.01, lambda: 0.5)
    with pytest.raises(ValueError):
        apply_jitter(10, -0.01, lambda: 0.5)


def test_parse_retry_after():
    assert parse_retry_after(" 12 ", 60) == 12.0
    assert parse_retry_after("60", 60) == 60.0
    assert parse_retry_after("61", 60) == 60.0
    assert parse_retry_after("0", 60) == 0.0


@pytest.mark.parametrize("bad", [None, "", "  ", "-5", "1.5", "Wed, 21 Oct 2015"])
def test_parse_retry_after_invalid(bad):
    assert parse_retry_after(bad, 60) is None


def test_failing_then_ok_does_not_modify_input():
    errors = [TimeoutError()]
    first = failing_then_ok(errors, 1)
    second = failing_then_ok(errors, 2)
    with pytest.raises(TimeoutError):
        first()
    assert first() == 1
    assert errors and len(errors) == 1
    with pytest.raises(TimeoutError):
        second()
    assert second() == 2
