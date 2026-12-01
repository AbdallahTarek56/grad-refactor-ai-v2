"""A least-recently-used cache that keeps hit, miss and eviction counts."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Callable, Hashable

EvictHook = Callable[[Hashable, Any], None]


class LRUCache:
    """Bounded mapping that evicts the least recently used entry when full.

    A successful get() or a put() makes the key the most recently used.
    peek() and the `in` operator do not change recency or statistics.
    """

    def __init__(self, capacity: int, on_evict: EvictHook | None = None) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = capacity
        self._data: OrderedDict[Hashable, Any] = OrderedDict()
        self._on_evict = on_evict
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: Hashable) -> bool:
        return key in self._data

    def get(self, key: Hashable, default: Any = None) -> Any:
        """Return the value for `key` and mark it most recently used.

        Counts a hit when the key is present, otherwise counts a miss and
        returns `default` (None unless given).
        """
        if key in self._data:
            self._data.move_to_end(key)
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return default

    def peek(self, key: Hashable) -> Any:
        """Return the value for `key` without touching recency or counters.

        Raises KeyError when the key is absent.
        """
        return self._data[key]

    def put(self, key: Hashable, value: Any) -> None:
        """Store `value` under `key` as the most recently used entry.

        Replacing an existing key never evicts. Inserting a new key into a
        full cache first evicts the least recently used entry, increments
        `evictions` and calls on_evict(key, value) for the evicted entry.
        """
        if key in self._data:
            self._data[key] = value
            self._data.move_to_end(key)
            return
        if len(self._data) >= self.capacity:
            self._evict_oldest()
        self._data[key] = value

    def _evict_oldest(self) -> Hashable:
        old_key, old_value = self._data.popitem(last=False)
        self.evictions += 1
        if self._on_evict is not None:
            self._on_evict(old_key, old_value)
        return old_key

    def delete(self, key: Hashable) -> bool:
        """Remove `key`; return True if it was present and False otherwise.

        Deleting is not an eviction: the counter and hook are not touched.
        """
        if key not in self._data:
            return False
        del self._data[key]
        return True

    def resize(self, capacity: int) -> list[Hashable]:
        """Change the capacity, evicting least recently used entries to fit.

        Returns the evicted keys in eviction order (oldest first); growing the
        cache returns []. Raises ValueError for a capacity below 1.
        """
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = capacity
        evicted = []
        while len(self._data) > self.capacity:
            evicted.append(self._evict_oldest())
        return evicted

    def keys_by_recency(self) -> list[Hashable]:
        """Return the keys from least recently used to most recently used."""
        return list(self._data.keys())

    def hit_ratio(self) -> float:
        """Return hits / (hits + misses) rounded to 4 decimals, or 0.0 before any lookup."""
        lookups = self.hits + self.misses
        if lookups == 0:
            return 0.0
        return round(self.hits / lookups, 4)

    def stats(self) -> dict[str, int | float]:
        """Return a snapshot dict with keys size, capacity, hits, misses, evictions, hit_ratio."""
        return {
            "size": len(self._data),
            "capacity": self.capacity,
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "hit_ratio": self.hit_ratio(),
        }

    def clear_stats(self) -> None:
        """Reset hits, misses and evictions to 0 while keeping the cached entries."""
        self.hits = 0
        self.misses = 0
        self.evictions = 0


_MISSING = object()


def memoize(cache: LRUCache) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator that caches a function's results in `cache` by positional args.

    The cache key is the tuple of positional arguments. Keyword arguments are
    not supported and raise TypeError. A cached None is returned as a hit
    rather than recomputed.
    """

    def decorate(func: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if kwargs:
                raise TypeError("memoized functions take positional arguments only")
            found = cache.get(args, _MISSING)
            if found is not _MISSING:
                return found
            result = func(*args)
            cache.put(args, result)
            return result

        wrapper.__name__ = func.__name__
        return wrapper

    return decorate


def warm(cache: LRUCache, items: list[tuple[Hashable, Any]] | None = None) -> int:
    """Insert (key, value) pairs in order and return how many keys were new.

    Pairs whose key is already cached are updated but not counted. Statistics
    for hits and misses are not changed. None or [] inserts nothing and returns 0.
    """
    added = 0
    for key, value in items or []:
        if key not in cache:
            added += 1
        cache.put(key, value)
    return added
