import pytest

from subject import LRUCache, memoize, warm


def test_capacity_validation():
    with pytest.raises(ValueError):
        LRUCache(0)
    assert LRUCache(1).capacity == 1


def test_get_hit_and_miss_counts():
    cache = LRUCache(2)
    cache.put("a", 1)
    assert cache.get("a") == 1
    assert cache.get("b") is None
    assert cache.get("c", 42) == 42
    assert (cache.hits, cache.misses) == (1, 2)


def test_eviction_of_least_recent():
    cache = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.get("a")
    cache.put("c", 3)
    assert "b" not in cache
    assert cache.keys_by_recency() == ["a", "c"]
    assert cache.evictions == 1


def test_fill_exactly_to_capacity_no_eviction():
    cache = LRUCache(3)
    for key in "abc":
        cache.put(key, key.upper())
    assert len(cache) == 3
    assert cache.evictions == 0
    cache.put("d", "D")
    assert len(cache) == 3
    assert cache.evictions == 1
    assert cache.keys_by_recency() == ["b", "c", "d"]


def test_replace_existing_does_not_evict_and_moves_to_end():
    cache = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 10)
    assert cache.evictions == 0
    assert cache.keys_by_recency() == ["b", "a"]
    assert cache.peek("a") == 10


def test_on_evict_hook_receives_key_and_value():
    seen = []
    cache = LRUCache(1, on_evict=lambda k, v: seen.append((k, v)))
    cache.put("x", 9)
    cache.put("y", 8)
    assert seen == [("x", 9)]


def test_peek_does_not_change_state():
    cache = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.peek("a") == 1
    assert cache.keys_by_recency() == ["a", "b"]
    assert (cache.hits, cache.misses) == (0, 0)
    with pytest.raises(KeyError):
        cache.peek("zzz")


def test_contains_does_not_count():
    cache = LRUCache(2)
    cache.put("a", 1)
    assert "a" in cache
    assert "b" not in cache
    assert (cache.hits, cache.misses) == (0, 0)


def test_delete():
    seen = []
    cache = LRUCache(2, on_evict=lambda k, v: seen.append(k))
    cache.put("a", 1)
    assert cache.delete("a") is True
    assert cache.delete("a") is False
    assert cache.evictions == 0
    assert seen == []


def test_resize_shrinks_oldest_first():
    cache = LRUCache(4)
    for key in "abcd":
        cache.put(key, 0)
    cache.get("a")
    assert cache.resize(2) == ["b", "c"]
    assert cache.keys_by_recency() == ["d", "a"]
    assert cache.evictions == 2
    assert cache.capacity == 2


def test_resize_grow_and_invalid():
    cache = LRUCache(2)
    cache.put("a", 1)
    assert cache.resize(5) == []
    assert cache.capacity == 5
    with pytest.raises(ValueError):
        cache.resize(0)


def test_resize_to_current_size_evicts_nothing():
    cache = LRUCache(3)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.resize(2) == []
    assert len(cache) == 2


def test_hit_ratio():
    cache = LRUCache(2)
    assert cache.hit_ratio() == 0.0
    cache.put("a", 1)
    cache.get("a")
    cache.get("a")
    cache.get("x")
    assert cache.hit_ratio() == 0.6667


def test_stats_and_clear_stats():
    cache = LRUCache(1)
    cache.put("a", 1)
    cache.get("a")
    cache.get("b")
    cache.put("c", 3)
    assert cache.stats() == {
        "size": 1,
        "capacity": 1,
        "hits": 1,
        "misses": 1,
        "evictions": 1,
        "hit_ratio": 0.5,
    }
    cache.clear_stats()
    assert (cache.hits, cache.misses, cache.evictions) == (0, 0, 0)
    assert len(cache) == 1


def test_memoize_caches_by_args():
    calls = []
    cache = LRUCache(4)

    @memoize(cache)
    def power(base, exp):
        calls.append((base, exp))
        return base**exp

    assert power(2, 3) == 8
    assert power(3, 2) == 9
    assert power(2, 3) == 8
    assert calls == [(2, 3), (3, 2)]
    assert (cache.hits, cache.misses) == (1, 2)
    assert power.__name__ == "power"


def test_memoize_caches_none_result():
    calls = []
    cache = LRUCache(2)

    @memoize(cache)
    def nothing(x):
        calls.append(x)
        return None

    nothing(1)
    nothing(1)
    assert calls == [1]


def test_memoize_rejects_kwargs():
    @memoize(LRUCache(2))
    def f(x):
        return x

    with pytest.raises(TypeError):
        f(x=1)


def test_warm_counts_new_keys_only():
    cache = LRUCache(5)
    cache.put("a", 0)
    assert warm(cache, [("a", 1), ("b", 2), ("c", 3)]) == 2
    assert cache.peek("a") == 1
    assert (cache.hits, cache.misses) == (0, 0)
    assert warm(cache) == 0
    assert warm(cache, []) == 0


def test_caches_do_not_share_state():
    first = LRUCache(2)
    second = LRUCache(2)
    first.put("a", 1)
    first.get("a")
    assert "a" not in second
    assert second.hits == 0
