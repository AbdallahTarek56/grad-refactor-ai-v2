"""Tide table: find high and low water in sampled heights and plan safe crossings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

Sample = tuple[datetime, float]  # (time, height in meters above chart datum)


@dataclass(frozen=True)
class TideEvent:
    kind: str  # "high" or "low"
    at: datetime
    height: float


def interpolate(samples: list[Sample], at: datetime) -> float:
    """Return the height at `at` by straight-line interpolation between neighbouring samples.

    Samples may come in any order. A time equal to a sample returns that sample's
    height. A time before the first or after the last sample raises ValueError,
    as does an empty list. The result is rounded to 2 decimals.
    """
    ordered = sorted(samples)
    if not ordered or not ordered[0][0] <= at <= ordered[-1][0]:
        raise ValueError("time outside the sampled range")
    for (t0, h0), (t1, h1) in zip(ordered, ordered[1:]):
        if t0 <= at <= t1:
            fraction = (at - t0).total_seconds() / (t1 - t0).total_seconds()
            return round(h0 + (h1 - h0) * fraction, 2)
    return round(ordered[0][1], 2)


def find_extremes(samples: list[Sample]) -> list[TideEvent]:
    """Return high and low waters found among the samples, in time order.

    A sample (not the first or last) is a high when it is strictly above the
    previous sample and at least the next one; a low is strictly below the
    previous and at most the next. On a flat top or bottom the first sample of
    the plateau is reported. Fewer than three samples give an empty list.
    """
    ordered = sorted(samples)
    events = []
    for index in range(1, len(ordered) - 1):
        before, (at, height), after = ordered[index - 1][1], ordered[index], ordered[index + 1][1]
        if height > before and height >= after:
            events.append(TideEvent("high", at, height))
        elif height < before and height <= after:
            events.append(TideEvent("low", at, height))
    return events


def clean_events(events: list[TideEvent], min_change: float = 0.3) -> list[TideEvent]:
    """Remove wiggles so highs and lows alternate.

    Walking in order: an event of the same kind as the last kept one replaces it
    when it is more extreme (higher high or lower low), otherwise it is dropped.
    An event of the other kind is kept only when it differs from the last kept
    height by at least min_change meters.
    """
    kept: list[TideEvent] = []
    for event in events:
        if not kept:
            kept.append(event)
            continue
        last = kept[-1]
        if event.kind == last.kind:
            more_extreme = event.height > last.height if event.kind == "high" else event.height < last.height
            if more_extreme:
                kept[-1] = event
        elif abs(event.height - last.height) >= min_change - 1e-9:
            kept.append(event)
    return kept


def tidal_ranges(events: list[TideEvent]) -> list[float]:
    """Return the absolute height change between each pair of neighbouring events, rounded to 2 decimals."""
    return [round(abs(b.height - a.height), 2) for a, b in zip(events, events[1:])]


def next_event(events: list[TideEvent], now: datetime, kind: str | None = None) -> TideEvent | None:
    """Return the first event strictly after `now`, optionally only of `kind` ("high"/"low").

    An unknown kind raises ValueError. None when nothing follows.
    """
    if kind not in (None, "high", "low"):
        raise ValueError(f"unknown kind: {kind!r}")
    for event in sorted(events, key=lambda e: e.at):
        if event.at > now and (kind is None or event.kind == kind):
            return event
    return None


def safe_windows(samples: list[Sample], max_height: float) -> list[tuple[datetime, datetime]]:
    """Return (first, last) sample times of each run of samples with height <= max_height.

    Runs are found in time order; a single qualifying sample makes a window whose
    start equals its end.
    """
    windows = []
    start: datetime | None = None
    previous: datetime | None = None
    for at, height in sorted(samples):
        if height <= max_height:
            if start is None:
                start = at
            previous = at
        elif start is not None:
            windows.append((start, previous))
            start = None
    if start is not None:
        windows.append((start, previous))
    return windows


def daily_summary(events: list[TideEvent]) -> dict[str, tuple[int, int]]:
    """Return {"YYYY-MM-DD": (number of highs, number of lows)} for each date that has events."""
    summary: dict[str, tuple[int, int]] = {}
    for event in events:
        key = event.at.date().isoformat()
        highs, lows = summary.get(key, (0, 0))
        if event.kind == "high":
            highs += 1
        else:
            lows += 1
        summary[key] = (highs, lows)
    return summary
