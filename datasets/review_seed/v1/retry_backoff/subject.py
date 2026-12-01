"""Retry policy with exponential backoff and a delay cap.

Sleeping and randomness are injected so that callers (and tests) control
time: `run` takes a `sleep` callable, and jitter takes a `rand` callable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


class RetryError(Exception):
    """Raised when every attempt failed with a retryable error."""

    def __init__(self, attempts: int, last_error: BaseException) -> None:
        super().__init__(f"gave up after {attempts} attempts: {last_error!r}")
        self.attempts = attempts
        self.last_error = last_error


@dataclass
class Outcome:
    """Result of a successful run: the value, attempts used and seconds slept."""

    value: Any
    attempts: int
    waited: float


@dataclass
class RetryPolicy:
    """Exponential backoff: delay(n) = base_delay * multiplier ** (n - 1), capped.

    max_attempts counts every call, including the first one, so a policy with
    max_attempts=3 calls the function at most three times and sleeps at most
    twice. Only exceptions that are instances of `retry_on` are retried.
    """

    base_delay: float = 0.5
    multiplier: float = 2.0
    max_delay: float = 30.0
    max_attempts: int = 4
    retry_on: tuple[type[BaseException], ...] = (ConnectionError, TimeoutError)

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.base_delay < 0 or self.max_delay < 0:
            raise ValueError("delays must not be negative")
        if self.multiplier < 1:
            raise ValueError("multiplier must be at least 1")

    def delay_for(self, retry_number: int) -> float:
        """Seconds to wait before retry number `retry_number` (1 = first retry).

        The value is base_delay * multiplier ** (retry_number - 1) and never
        more than max_delay. Raises ValueError when retry_number is below 1.
        """
        if retry_number < 1:
            raise ValueError("retry_number starts at 1")
        delay = self.base_delay * self.multiplier ** (retry_number - 1)
        return min(delay, self.max_delay)

    def schedule(self) -> list[float]:
        """Return the delays between attempts, in order (max_attempts - 1 values)."""
        return [self.delay_for(n) for n in range(1, self.max_attempts)]

    def total_wait(self) -> float:
        """Return the sum of schedule() rounded to 3 decimals (0.0 for one attempt)."""
        return round(sum(self.schedule()), 3)

    def should_retry(self, error: BaseException, attempts_made: int) -> bool:
        """Return True when `error` is retryable and attempts_made < max_attempts."""
        if not isinstance(error, self.retry_on):
            return False
        return attempts_made < self.max_attempts

    def run(self, func: Callable[[], Any], sleep: Callable[[float], None]) -> Outcome:
        """Call `func` until it succeeds or the attempts run out.

        After a retryable failure on attempt n, sleep(delay_for(n)) is called
        before the next attempt. A non-retryable exception is re-raised at
        once without sleeping. When the last allowed attempt fails with a
        retryable error, RetryError is raised carrying that error.
        """
        attempts = 0
        waited = 0.0
        while True:
            attempts += 1
            try:
                value = func()
            except self.retry_on as error:
                if not self.should_retry(error, attempts):
                    raise RetryError(attempts, error) from error
                delay = self.delay_for(attempts)
                sleep(delay)
                waited += delay
                continue
            return Outcome(value, attempts, waited)


def apply_jitter(delay: float, fraction: float, rand: Callable[[], float]) -> float:
    """Spread `delay` by up to +/- fraction of itself using rand() in [0, 1).

    The result is delay * (1 - fraction + 2 * fraction * rand()), so rand()
    returning 0 gives the low end and 0.5 gives `delay` unchanged. Raises
    ValueError when fraction is outside 0..1 inclusive.
    """
    if not 0 <= fraction <= 1:
        raise ValueError("fraction must be between 0 and 1")
    low = 1 - fraction
    return delay * (low + 2 * fraction * rand())


def parse_retry_after(header: str | None, max_delay: float) -> float | None:
    """Read a Retry-After header holding whole seconds.

    Returns the number of seconds as a float, capped at max_delay. Returns
    None for None, a blank value or anything that is not a non-negative
    integer (dates are not supported). Spaces around the number are ignored.
    """
    if header is None:
        return None
    text = header.strip()
    if not text.isdigit():
        return None
    return float(min(int(text), max_delay))


def failing_then_ok(failures: list[BaseException], value: Any) -> Callable[[], Any]:
    """Build a callable that raises each error in `failures` once, then returns `value`.

    Each call pops the next error from a private copy of the list, so the
    caller's list is not modified.
    """
    pending = list(failures)

    def call() -> Any:
        if pending:
            raise pending.pop(0)
        return value

    return call
