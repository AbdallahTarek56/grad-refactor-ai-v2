"""An in-process publish/subscribe event bus with wildcard topics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

Handler = Callable[[str, Any], None]


def validate_topic(topic: str, allow_wildcards: bool) -> list[str]:
    """Split a dotted topic into segments and check them.

    Segments may not be empty. "*" is only allowed (as a whole segment)
    when allow_wildcards is True. Raises ValueError otherwise.
    """
    segments = topic.split(".")
    for segment in segments:
        if not segment:
            raise ValueError(f"empty segment in topic {topic!r}")
        if "*" in segment and (not allow_wildcards or segment != "*"):
            raise ValueError(f"bad wildcard in topic {topic!r}")
    return segments


def topic_matches(pattern: str, topic: str) -> bool:
    """Return True when `topic` fits `pattern`.

    Both are dotted names compared segment by segment, case-sensitively.
    A "*" segment in the pattern matches exactly one segment of the topic,
    so "orders.*" matches "orders.paid" but not "orders" or "orders.a.b".
    """
    want = pattern.split(".")
    have = topic.split(".")
    if len(want) != len(have):
        return False
    return all(w == "*" or w == h for w, h in zip(want, have))


@dataclass
class Subscription:
    """A registered handler. Higher priority runs first."""

    token: int
    pattern: str
    handler: Handler
    priority: int
    once: bool
    calls: int = 0


class EventBus:
    """Delivers published events to the handlers whose pattern matches."""

    def __init__(self) -> None:
        self._subs: list[Subscription] = []
        self._next_token = 1
        self.errors: list[tuple[str, int, Exception]] = []
        self.published: dict[str, int] = {}

    def subscribe(self, pattern: str, handler: Handler, priority: int = 0, once: bool = False) -> int:
        """Register `handler(topic, payload)` for topics matching `pattern`.

        Returns a token (1, 2, 3, ... in subscription order) for unsubscribe().
        With once=True the subscription is removed after its first call.
        Raises ValueError for an invalid pattern.
        """
        validate_topic(pattern, allow_wildcards=True)
        token = self._next_token
        self._next_token += 1
        self._subs.append(Subscription(token, pattern, handler, priority, once))
        return token

    def unsubscribe(self, token: int) -> bool:
        """Remove the subscription with `token`; return False if there was none."""
        for index, sub in enumerate(self._subs):
            if sub.token == token:
                del self._subs[index]
                return True
        return False

    def matching(self, topic: str) -> list[Subscription]:
        """Return the subscriptions for `topic` in delivery order.

        Priority descending; equal priorities in subscription order.
        """
        found = [sub for sub in self._subs if topic_matches(sub.pattern, topic)]
        found.sort(key=lambda sub: (-sub.priority, sub.token))
        return found

    def publish(self, topic: str, payload: Any = None) -> int:
        """Deliver an event and return how many handlers were called.

        The topic must be concrete (no "*"); ValueError otherwise. Handlers
        are chosen before any of them runs, so subscribing or unsubscribing
        inside a handler only affects later publishes. An exception from a
        handler is caught, appended to `errors` as (topic, token, error),
        and delivery continues; a failed call still counts as called. Each
        publish increments published[topic].
        """
        validate_topic(topic, allow_wildcards=False)
        self.published[topic] = self.published.get(topic, 0) + 1
        called = 0
        for sub in self.matching(topic):
            if sub.once:
                self.unsubscribe(sub.token)
            sub.calls += 1
            called += 1
            try:
                sub.handler(topic, payload)
            except Exception as error:  # noqa: BLE001 - handlers are isolated
                self.errors.append((topic, sub.token, error))
        return called

    def clear(self, pattern: str | None = None) -> int:
        """Remove subscriptions whose pattern equals `pattern` (all when None).

        Returns how many were removed.
        """
        before = len(self._subs)
        if pattern is None:
            self._subs = []
        else:
            self._subs = [sub for sub in self._subs if sub.pattern != pattern]
        return before - len(self._subs)

    def busiest_topics(self, limit: int = 3) -> list[tuple[str, int]]:
        """Return up to `limit` (topic, publish count) pairs, highest count first, ties by topic."""
        rows = sorted(self.published.items(), key=lambda item: (-item[1], item[0]))
        return rows[:limit]


def collector(sink: list[tuple[str, Any]] | None = None) -> tuple[Handler, list[tuple[str, Any]]]:
    """Return a handler that appends (topic, payload) to a list, and that list.

    A new list is created when `sink` is None.
    """
    events = sink if sink is not None else []

    def handle(topic: str, payload: Any) -> None:
        events.append((topic, payload))

    return handle, events
