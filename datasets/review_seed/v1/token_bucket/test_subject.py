import pytest

from subject import LimiterRegistry, TokenBucket, parse_rate


class FakeClock:
    def __init__(self, start=100.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_parse_rate_variants():
    assert parse_rate("10/s") == 10.0
    assert parse_rate("30 / Min") == 0.5
    assert parse_rate("7200/hour") == 2.0
    assert parse_rate("120/m") == 2.0


@pytest.mark.parametrize("bad", ["10", "10/day", "0/s", "-3/s", "x/s"])
def test_parse_rate_rejects(bad):
    with pytest.raises(ValueError):
        parse_rate(bad)


def test_bucket_starts_full():
    clock = FakeClock()
    assert TokenBucket(5, 1, clock).available() == 5.0


def test_bucket_constructor_validation():
    clock = FakeClock()
    with pytest.raises(ValueError):
        TokenBucket(0, 1, clock)
    with pytest.raises(ValueError):
        TokenBucket(5, -1, clock)
    assert TokenBucket(5, 0, clock).rate == 0


def test_acquire_until_empty():
    clock = FakeClock()
    bucket = TokenBucket(3, 1, clock)
    assert [bucket.try_acquire() for _ in range(4)] == [True, True, True, False]
    assert bucket.granted == 3
    assert bucket.denied == 1


def test_acquire_exact_amount_succeeds():
    clock = FakeClock()
    bucket = TokenBucket(4, 1, clock)
    assert bucket.try_acquire(4) is True
    assert bucket.available() == 0.0


def test_denied_acquire_takes_nothing():
    clock = FakeClock()
    bucket = TokenBucket(4, 1, clock)
    bucket.try_acquire(3)
    assert bucket.try_acquire(2) is False
    assert bucket.available() == 1.0


def test_acquire_cost_validation():
    bucket = TokenBucket(4, 1, FakeClock())
    with pytest.raises(ValueError):
        bucket.try_acquire(0)
    with pytest.raises(ValueError):
        bucket.try_acquire(5)
    assert bucket.try_acquire(4) is True


def test_refill_over_time():
    clock = FakeClock()
    bucket = TokenBucket(10, 2, clock)
    bucket.try_acquire(10)
    clock.advance(1.5)
    assert bucket.available() == 3.0


def test_refill_capped_at_capacity():
    clock = FakeClock()
    bucket = TokenBucket(10, 2, clock)
    bucket.try_acquire(4)
    clock.advance(100)
    assert bucket.available() == 10.0


def test_clock_going_backwards_adds_nothing():
    clock = FakeClock()
    bucket = TokenBucket(10, 2, clock)
    bucket.try_acquire(6)
    clock.advance(-5)
    assert bucket.available() == 4.0
    clock.advance(6)
    assert bucket.available() == 6.0


def test_wait_time():
    clock = FakeClock()
    bucket = TokenBucket(10, 4, clock)
    assert bucket.wait_time(3) == 0.0
    bucket.try_acquire(10)
    assert bucket.wait_time(2) == 0.5
    assert bucket.granted == 1
    clock.advance(0.5)
    assert bucket.wait_time(2) == 0.0


def test_wait_time_zero_rate():
    clock = FakeClock()
    bucket = TokenBucket(2, 0, clock)
    bucket.try_acquire(2)
    assert bucket.wait_time() == float("inf")


def test_reset():
    clock = FakeClock()
    bucket = TokenBucket(3, 1, clock)
    bucket.try_acquire(3)
    bucket.try_acquire(1)
    bucket.reset()
    assert bucket.available() == 3.0
    assert (bucket.granted, bucket.denied) == (0, 0)


def test_registry_normalises_keys():
    clock = FakeClock()
    registry = LimiterRegistry(2, 1, clock)
    assert registry.allow("Alice ") is True
    assert registry.allow("alice") is True
    assert registry.allow("ALICE") is False
    assert registry.bucket(" alice") is registry.bucket("Alice")


def test_registry_blank_key():
    with pytest.raises(ValueError):
        LimiterRegistry(2, 1, FakeClock()).allow("   ")


def test_registry_keys_independent():
    clock = FakeClock()
    registry = LimiterRegistry(1, 1, clock)
    assert registry.allow("a") is True
    assert registry.allow("b") is True
    assert registry.allow("a") is False


def test_worst_offenders_order_and_limit():
    clock = FakeClock()
    registry = LimiterRegistry(1, 0, clock)
    for key, attempts in [("b", 3), ("a", 3), ("c", 2), ("d", 1)]:
        for _ in range(attempts):
            registry.allow(key)
    assert registry.worst_offenders() == [("a", 2), ("b", 2), ("c", 1)]
    assert registry.worst_offenders(1) == [("a", 2)]
    assert registry.worst_offenders(0) == []


def test_worst_offenders_empty():
    assert LimiterRegistry(1, 1, FakeClock()).worst_offenders() == []
