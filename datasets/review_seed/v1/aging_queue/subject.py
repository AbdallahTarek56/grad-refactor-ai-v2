"""A priority job queue where waiting jobs slowly gain priority (aging).

A larger priority number is more urgent. Times are whole seconds passed in
by the caller, so the queue never reads a clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class Job:
    """A queued job. `seq` records insertion order for tie-breaking."""

    job_id: str
    priority: int
    enqueued_at: int
    seq: int
    payload: Any = None


class AgingQueue:
    """Jobs gain `aging_step` priority for every full `aging_interval` seconds waited.

    Effective priority never exceeds `max_priority` when that is set (but a
    job pushed above the cap keeps its base priority).
    """

    def __init__(self, aging_interval: int, aging_step: int = 1, max_priority: int | None = None) -> None:
        if aging_interval < 1:
            raise ValueError("aging_interval must be at least 1 second")
        if aging_step < 0:
            raise ValueError("aging_step must not be negative")
        self.aging_interval = aging_interval
        self.aging_step = aging_step
        self.max_priority = max_priority
        self._jobs: dict[str, Job] = {}
        self._next_seq = 0
        self.popped = 0
        self.total_wait = 0

    def __len__(self) -> int:
        return len(self._jobs)

    def push(self, job_id: str, priority: int, now: int, payload: Any = None) -> None:
        """Add a job enqueued at time `now`.

        Raises ValueError when a job with the same id is already queued.
        """
        if job_id in self._jobs:
            raise ValueError(f"job {job_id!r} is already queued")
        self._jobs[job_id] = Job(job_id, priority, now, self._next_seq, payload)
        self._next_seq += 1

    def _effective(self, job: Job, now: int) -> int:
        waited = max(0, now - job.enqueued_at)
        boosted = job.priority + (waited // self.aging_interval) * self.aging_step
        if self.max_priority is not None and boosted > self.max_priority:
            return max(self.max_priority, job.priority)
        return boosted

    def effective_priority(self, job_id: str, now: int) -> int:
        """Return base priority + aging bonus at time `now`.

        The bonus is (now - enqueued_at) // aging_interval * aging_step, so a
        job gains its first step after exactly aging_interval seconds. Time
        before the enqueue time gives no bonus. Raises KeyError for an
        unknown id.
        """
        return self._effective(self._jobs[job_id], now)

    def _order_key(self, job: Job, now: int) -> tuple[int, int, int]:
        return (-self._effective(job, now), job.enqueued_at, job.seq)

    def ordered(self, now: int) -> list[tuple[str, int]]:
        """Return (job_id, effective_priority) in the order pop() would return them.

        Highest effective priority first; ties go to the earlier enqueued_at
        and then to the job pushed first.
        """
        jobs = sorted(self._jobs.values(), key=lambda job: self._order_key(job, now))
        return [(job.job_id, self._effective(job, now)) for job in jobs]

    def peek(self, now: int) -> Job:
        """Return the job pop() would return, without removing it.

        Raises IndexError when the queue is empty.
        """
        if not self._jobs:
            raise IndexError("peek from an empty queue")
        return min(self._jobs.values(), key=lambda job: self._order_key(job, now))

    def pop(self, now: int) -> Job:
        """Remove and return the most urgent job at time `now`.

        Adds now - enqueued_at to `total_wait` and increments `popped`.
        Raises IndexError when the queue is empty.
        """
        job = self.peek(now)
        del self._jobs[job.job_id]
        self.popped += 1
        self.total_wait += now - job.enqueued_at
        return job

    def cancel(self, job_id: str) -> bool:
        """Remove a queued job without counting it as popped; False if unknown."""
        return self._jobs.pop(job_id, None) is not None

    def average_wait(self) -> float:
        """Mean seconds waited by popped jobs, rounded to 2 decimals; 0.0 if none."""
        if self.popped == 0:
            return 0.0
        return round(self.total_wait / self.popped, 2)

    def starving(self, now: int, threshold: int) -> list[str]:
        """Return ids of jobs that have waited at least `threshold` seconds.

        Sorted by wait time, longest first; equal waits by job id.
        """
        rows = [(now - job.enqueued_at, job.job_id) for job in self._jobs.values()]
        rows = [row for row in rows if row[0] >= threshold]
        rows.sort(key=lambda row: (-row[0], row[1]))
        return [job_id for _, job_id in rows]


def drain(queue: AgingQueue, start: int, seconds_per_job: int, limit: int | None = None) -> list[str]:
    """Pop jobs one after another, the clock moving `seconds_per_job` per pop.

    The first pop happens at `start`, the next at start + seconds_per_job
    and so on. Stops when the queue is empty or after `limit` pops. Returns
    the popped ids in order.
    """
    order: list[str] = []
    now = start
    while len(queue) and (limit is None or len(order) < limit):
        order.append(queue.pop(now).job_id)
        now += seconds_per_job
    return order
