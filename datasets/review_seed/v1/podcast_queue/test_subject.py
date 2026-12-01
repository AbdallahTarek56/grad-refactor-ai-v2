from datetime import datetime

import pytest

from subject import Episode, PodcastQueue, format_remaining, is_finished, remaining_seconds

E1 = Episode("e1", "Show A", "Ep 1", 3600, datetime(2026, 11, 1, 8))
E2 = Episode("e2", "Show B", "Ep 2", 1800, datetime(2026, 11, 3, 8))
E3 = Episode("e3", "Show A", "Ep 3", 2700, datetime(2026, 11, 2, 8))
E0 = Episode("e0", "Show C", "Ep 0", 600, datetime(2026, 11, 3, 8))


def queue():
    q = PodcastQueue()
    q.add(E1)
    q.add(E2)
    q.add(E3, front=True)
    return q


def test_is_finished_tail_inclusive():
    assert is_finished(3570, 3600) is True
    assert is_finished(3569, 3600) is False
    assert is_finished(3600, 3600) is True
    assert is_finished(3700, 3600) is True


def test_remaining_seconds_speeds():
    assert remaining_seconds(600, 3600) == 3000
    assert remaining_seconds(600, 3600, 1.5) == 2000
    assert remaining_seconds(600, 3600, 2.0) == 1500
    assert remaining_seconds(0, 1001, 1.25) == 801


def test_remaining_seconds_edges():
    assert remaining_seconds(4000, 3600) == 0
    for speed in (3.0, 1.1, 0):
        with pytest.raises(ValueError):
            remaining_seconds(0, 100, speed)


def test_format_remaining():
    assert format_remaining(0) == "done"
    assert format_remaining(1) == "<1m left"
    assert format_remaining(59) == "<1m left"
    assert format_remaining(60) == "1m left"
    assert format_remaining(3599) == "59m left"
    assert format_remaining(3600) == "1h 0m left"
    assert format_remaining(5430) == "1h 30m left"
    with pytest.raises(ValueError):
        format_remaining(-1)


def test_add_back_and_front():
    q = PodcastQueue()
    assert q.add(E1) == 1
    assert q.add(E2) == 2
    assert q.add(E3, front=True) == 3
    assert q.order == ["e3", "e1", "e2"]


def test_add_duplicate_rejected():
    q = queue()
    with pytest.raises(ValueError):
        q.add(E1)
    assert len(q.order) == 3


def test_save_position_clamps():
    q = queue()
    assert q.save_position("e1", 600) is False
    assert q.positions["e1"] == 600
    assert q.save_position("e1", -50) is False
    assert q.positions["e1"] == 0


def test_save_position_finishes_at_tail():
    q = queue()
    q.save_position("e1", 600)
    assert q.save_position("e1", 3569) is False
    assert q.save_position("e1", 3570) is True
    assert q.order == ["e3", "e2"]
    assert "e1" not in q.positions
    assert "e1" not in q.episodes
    assert q.finished == ["e1"]


def test_finished_cannot_be_added_again():
    q = queue()
    assert q.save_position("e2", 99999) is True
    with pytest.raises(ValueError):
        q.add(E2)
    with pytest.raises(KeyError):
        q.save_position("e2", 10)


def test_resume_point_rewinds():
    q = queue()
    assert q.resume_point("e1") == 0
    q.save_position("e1", 3)
    assert q.resume_point("e1") == 0
    q.save_position("e1", 600)
    assert q.resume_point("e1") == 595
    with pytest.raises(KeyError):
        q.resume_point("nope")


def test_progress_pct_rounds_down():
    q = queue()
    q.save_position("e1", 600)
    q.save_position("e2", 900)
    assert q.progress_pct("e1") == 16
    assert q.progress_pct("e2") == 50
    assert q.progress_pct("e3") == 0


def test_sort_by_published():
    q = queue()
    assert q.sort_by_published() == ["e1", "e3", "e2"]
    assert q.order == ["e1", "e3", "e2"]
    assert q.sort_by_published(newest_first=True) == ["e2", "e3", "e1"]


def test_sort_by_published_ties_by_id():
    q = queue()
    q.add(E0)
    assert q.sort_by_published() == ["e1", "e3", "e0", "e2"]
    assert q.sort_by_published(newest_first=True) == ["e0", "e2", "e3", "e1"]


def test_in_progress_order():
    q = queue()
    q.save_position("e1", 600)
    q.save_position("e2", 900)
    assert q.in_progress() == ["e2", "e1"]


def test_in_progress_ties_keep_queue_order():
    q = queue()
    q.save_position("e2", 900)
    q.save_position("e3", 1350)
    q.save_position("e1", 0)
    assert q.in_progress() == ["e3", "e2"]


def test_total_remaining():
    q = queue()
    q.save_position("e1", 600)
    assert q.total_remaining() == 7500
    assert q.total_remaining(2.0) == 3750
    assert q.total_remaining(1.25) == 6000
    assert PodcastQueue().total_remaining() == 0


def test_total_remaining_drops_finished():
    q = queue()
    q.save_position("e3", 2690)
    assert q.total_remaining() == 5400


def test_queues_do_not_share_state():
    a, b = queue(), PodcastQueue()
    a.save_position("e1", 100)
    assert b.positions == {}
    assert b.order == []
    assert b.finished == []
