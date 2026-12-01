"""Token bucket rate limiting with an injected clock.

The clock is any zero-argument callable that returns the current time in
seconds as a float. Nothing here reads the system time.
"""

from __future__ import annotations

from typing import Callable

Clock = Callable[[], float]

_PERIODS = {
    "s": 1.0,
    "sec": 1.0,
    "second": 1.0,
    "m": 60.0,
    "min": 60.0,
    "minute": 60.0,
    "h": 3600.0,
    "hour": 3600.0,
}


def parse_rate(text: str) -> float:
    """Parse "<count>/<period>" into tokens per second.

    The period is one of s, sec, second, m, min, minute, h, hour, matched
    case-insensitively after stripping spaces, so "30 / Min" gives 0.5.
    The count must be a positive integer. Raises ValueError for a missing
    slash, an unknown period or a count below 1.
    """
    if "/" not in text:
        raise ValueError(f"rate needs a slash: {text!r}")
    count_text, period_text = text.split("/", 1)
    period = period_text.strip().lower()
    if period not in _PERIODS:
        raise ValueError(f"unknown period {period_text!r}")
    try:
        count = int(count_text.strip())
    except ValueError:
        raise ValueError(f"bad count {count_text!r}") from None
    if count < 1:
        raise ValueError("count must be at least 1")
    return count / _PERIODS[period]


class TokenBucket:
    """A bucket that holds up to `capacity` tokens and refills continuously.

    The bucket starts full. Tokens are added at `rate` per second of clock
    time and never exceed capacity. If the clock goes backwards no tokens
    are added and the reference time is left unchanged.
    """

    def __init__(self, capacity: float, rate: float, clock: Clock) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        if rate < 0:
            raise ValueError("rate must not be negative")
        self.capacity = capacity
        self.rate = rate
        self._clock = clock
        self._tokens = float(capacity)
        self._last = clock()
        self.granted = 0
        self.denied = 0

    def _refill(self) -> None:
        now = self._clock()
        elapsed = now - self._last
        if elapsed <= 0:
            return
        self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
        self._last = now

    def available(self) -> float:
        """Return the number of tokens available right now (after refilling)."""
        self._refill()
        return self._tokens

    def try_acquire(self, cost: float = 1) -> bool:
        """Take `cost` tokens if at least that many are available.

        Returns True and removes the tokens when tokens >= cost (an exact match
        succeeds), otherwise returns False and removes nothing. Updates the
        granted or denied counter. Raises ValueError when cost is not positive
        or is larger than the capacity.
        """
        if cost <= 0:
            raise ValueError("cost must be positive")
        if cost > self.capacity:
            raise ValueError("cost exceeds capacity")
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            self.granted += 1
            return True
        self.denied += 1
        return False

    def wait_time(self, cost: float = 1) -> float:
        """Seconds until `cost` tokens will be available; 0.0 if they already are.

        Returns float("inf") when the rate is zero and the tokens are short.
        Does not consume tokens or touch the counters.
        """
        self._refill()
        missing = cost - self._tokens
        if missing <= 0:
            return 0.0
        if self.rate == 0:
            return float("inf")
        return missing / self.rate

    def reset(self) -> None:
        """Refill the bucket to capacity and zero both counters."""
        self._tokens = float(self.capacity)
        self._last = self._clock()
        self.granted = 0
        self.denied = 0


def _normalise_key(key: str) -> str:
    cleaned = key.strip().lower()
    if not cleaned:
        raise ValueError("key must not be blank")
    return cleaned


class LimiterRegistry:
    """One token bucket per client key, created on first use.

    Keys are compared after stripping spaces and lower-casing, so "Alice "
    and "alice" share a bucket.
    """

    def __init__(self, capacity: float, rate: float, clock: Clock) -> None:
        self._capacity = capacity
        self._rate = rate
        self._clock = clock
        self._buckets: dict[str, TokenBucket] = {}

    def bucket(self, key: str) -> TokenBucket:
        """Return the bucket for `key`, creating a full one if needed.

        Raises ValueError for a blank key.
        """
        name = _normalise_key(key)
        if name not in self._buckets:
            self._buckets[name] = TokenBucket(self._capacity, self._rate, self._clock)
        return self._buckets[name]

    def allow(self, key: str, cost: float = 1) -> bool:
        """Try to take `cost` tokens from the key's bucket; see TokenBucket.try_acquire."""
        return self.bucket(key).try_acquire(cost)

    def worst_offenders(self, limit: int = 3) -> list[tuple[str, int]]:
        """Return up to `limit` (key, denied) pairs for keys with at least one denial.

        Sorted by denied count descending, then key ascending. limit 0 gives [].
        """
        rows = [(name, b.denied) for name, b in self._buckets.items() if b.denied > 0]
        rows.sort(key=lambda row: (-row[1], row[0]))
        return rows[:limit]
