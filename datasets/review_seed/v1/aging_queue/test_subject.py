import pytest

from subject import AgingQueue, drain


def test_constructor_validation():
    with pytest.raises(ValueError):
        AgingQueue(0)
    with pytest.raises(ValueError):
        AgingQueue(10, aging_step=-1)
    assert AgingQueue(1, aging_step=0).aging_step == 0


def test_push_duplicate_raises():
    queue = AgingQueue(10)
    queue.push("a", 1, 0)
    with pytest.raises(ValueError):
        queue.push("a", 2, 5)
    assert len(queue) == 1


def test_effective_priority_steps_at_interval():
    queue = AgingQueue(60, aging_step=2)
    queue.push("a", 5, 100)
    assert queue.effective_priority("a", 100) == 5
    assert queue.effective_priority("a", 159) == 5
    assert queue.effective_priority("a", 160) == 7
    assert queue.effective_priority("a", 279) == 9


def test_effective_priority_before_enqueue_and_unknown():
    queue = AgingQueue(10)
    queue.push("a", 3, 100)
    assert queue.effective_priority("a", 50) == 3
    with pytest.raises(KeyError):
        queue.effective_priority("b", 100)


def test_max_priority_cap():
    queue = AgingQueue(10, max_priority=6)
    queue.push("low", 1, 0)
    queue.push("high", 9, 0)
    assert queue.effective_priority("low", 50) == 6
    assert queue.effective_priority("low", 60) == 6
    assert queue.effective_priority("low", 49) == 5
    assert queue.effective_priority("high", 100) == 9


def test_pop_highest_priority_first():
    queue = AgingQueue(1000)
    queue.push("a", 1, 0)
    queue.push("b", 5, 0)
    queue.push("c", 3, 0)
    assert [queue.pop(0).job_id for _ in range(3)] == ["b", "c", "a"]


def test_aging_lets_old_job_win():
    queue = AgingQueue(10, aging_step=2)
    queue.push("old", 0, 0)
    queue.push("new", 5, 25)
    assert queue.peek(29).job_id == "new"
    assert queue.peek(30).job_id == "old"


def test_ties_by_enqueue_time_then_insertion():
    queue = AgingQueue(1000)
    queue.push("late", 2, 5)
    queue.push("early", 2, 1)
    queue.push("early2", 2, 1)
    assert queue.ordered(10) == [("early", 2), ("early2", 2), ("late", 2)]


def test_peek_does_not_remove():
    queue = AgingQueue(10)
    queue.push("a", 1, 0, payload={"x": 1})
    job = queue.peek(0)
    assert job.payload == {"x": 1}
    assert len(queue) == 1
    assert queue.popped == 0


def test_pop_and_peek_empty():
    queue = AgingQueue(10)
    with pytest.raises(IndexError):
        queue.pop(0)
    with pytest.raises(IndexError):
        queue.peek(0)


def test_pop_updates_wait_stats():
    queue = AgingQueue(100)
    queue.push("a", 1, 10)
    queue.push("b", 1, 20)
    queue.pop(15)
    queue.pop(40)
    assert queue.popped == 2
    assert queue.total_wait == 25
    assert queue.average_wait() == 12.5


def test_average_wait_rounding_and_empty():
    queue = AgingQueue(100)
    assert queue.average_wait() == 0.0
    for name, at in [("a", 0), ("b", 0), ("c", 0)]:
        queue.push(name, 1, at)
    queue.pop(1)
    queue.pop(1)
    queue.pop(2)
    assert queue.average_wait() == 1.33


def test_cancel():
    queue = AgingQueue(10)
    queue.push("a", 1, 0)
    assert queue.cancel("a") is True
    assert queue.cancel("a") is False
    assert len(queue) == 0
    assert queue.popped == 0


def test_starving_threshold_inclusive_and_order():
    queue = AgingQueue(10)
    queue.push("b", 1, 0)
    queue.push("a", 1, 0)
    queue.push("c", 1, 40)
    queue.push("d", 1, 51)
    assert queue.starving(100, 60) == ["a", "b", "c"]
    assert queue.starving(100, 61) == ["a", "b"]
    assert queue.starving(100, 1000) == []


def test_ordered_shows_effective_priority():
    queue = AgingQueue(5, aging_step=3)
    queue.push("x", 0, 0)
    queue.push("y", 4, 10)
    assert queue.ordered(10) == [("x", 6), ("y", 4)]


def test_drain_moves_clock():
    queue = AgingQueue(10)
    queue.push("a", 5, 0)
    queue.push("b", 2, 0)
    queue.push("c", 4, 30)
    assert drain(queue, 0, 30) == ["a", "b", "c"]
    assert queue.total_wait == 0 + 30 + 30


def test_drain_limit():
    queue = AgingQueue(10)
    for name in "abc":
        queue.push(name, 1, 0)
    assert drain(queue, 0, 1, limit=2) == ["a", "b"]
    assert len(queue) == 1
    assert drain(queue, 5, 1, limit=0) == []


def test_queues_independent():
    first = AgingQueue(10)
    second = AgingQueue(10)
    first.push("a", 1, 0)
    assert len(second) == 0
    second.push("a", 1, 0)
    assert len(first) == 1
