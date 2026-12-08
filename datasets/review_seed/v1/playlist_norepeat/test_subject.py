import random

import pytest

from subject import Player, Track, artist_key, format_duration, parse_duration

TRACKS = [
    Track("a", "Song A", "The Band", 200),
    Track("b", "Song B", "band", 180),
    Track("c", "Song C", "Solo", 240),
    Track("d", "Song D", "Duo", 100),
    Track("e", "Song E", "Trio", 150),
]


def player(window=2, artist_window=0):
    return Player(TRACKS, window, artist_window)


def test_parse_duration_forms():
    assert parse_duration("3:45") == 225
    assert parse_duration("0:00") == 0
    assert parse_duration(" 1:02:03 ") == 3723
    assert parse_duration("10:59") == 659
    assert parse_duration("75:00") == 4500


def test_parse_duration_errors():
    for text in ("3:60", "1:60:00", "3", "a:bc", "-1:00", "1:2:3:4", ""):
        with pytest.raises(ValueError):
            parse_duration(text)


def test_format_duration():
    assert format_duration(225) == "3:45"
    assert format_duration(0) == "0:00"
    assert format_duration(3599) == "59:59"
    assert format_duration(3600) == "1:00:00"
    assert format_duration(3723) == "1:02:03"
    with pytest.raises(ValueError):
        format_duration(-1)


def test_artist_key():
    assert artist_key("  The  Beatles ") == "beatles"
    assert artist_key("THE WHO") == "who"
    assert artist_key("Theory") == "theory"


def test_negative_windows_rejected():
    with pytest.raises(ValueError):
        Player(TRACKS, window=-1)
    with pytest.raises(ValueError):
        Player(TRACKS, artist_window=-1)


def test_window_blocks_recent_repeat():
    p = player(window=2)
    p.play("a")
    p.play("c")
    assert p.can_play("a") is False
    p.play("d")
    assert p.can_play("a") is True
    assert p.can_play("d") is False


def test_play_raises_when_blocked_and_keeps_history():
    p = player(window=2)
    p.play("a")
    with pytest.raises(ValueError):
        p.play("a")
    with pytest.raises(KeyError):
        p.play("zz")
    assert p.history == ["a"]


def test_zero_window_allows_repeat():
    p = player(window=0)
    p.play("a")
    p.play("a")
    assert p.history == ["a", "a"]


def test_artist_window_uses_artist_key():
    p = player(window=2, artist_window=1)
    p.play("a")
    assert p.can_play("b") is False
    p.play("c")
    assert p.can_play("b") is True


def test_artist_window_size():
    p = player(window=0, artist_window=2)
    p.play("a")
    p.play("c")
    assert p.can_play("b") is False
    p.play("d")
    assert p.can_play("b") is True


def test_play_returns_track():
    assert player().play("c") == TRACKS[2]


def test_enqueue_returns_length_and_is_atomic():
    p = player()
    assert p.enqueue("a", "b") == 2
    assert p.enqueue("a") == 3
    with pytest.raises(KeyError):
        p.enqueue("c", "zz")
    assert p.queue == ["a", "b", "a"]


def test_next_track_skips_blocked_keeping_order():
    p = player(window=2, artist_window=1)
    p.enqueue("a", "b", "c")
    assert p.next_track().track_id == "a"
    assert p.next_track().track_id == "c"
    assert p.queue == ["b"]
    assert p.next_track().track_id == "b"
    assert p.queue == []
    assert p.next_track() is None


def test_next_track_none_leaves_queue():
    p = player(window=3)
    p.play("a")
    p.enqueue("a")
    assert p.next_track() is None
    assert p.queue == ["a"]
    assert p.history == ["a"]


def test_play_counts_order():
    p = player(window=2)
    for track_id in ("c", "a", "d", "e", "a"):
        p.play(track_id)
    assert p.play_counts() == [("a", 2), ("c", 1), ("d", 1), ("e", 1)]
    assert player().play_counts() == []


def test_queue_seconds():
    p = player()
    assert p.queue_seconds() == 0
    p.enqueue("a", "c", "a")
    assert p.queue_seconds() == 640
    p.next_track()
    assert p.queue_seconds() == 440


def test_shuffle_queue_seeded():
    p = player()
    p.enqueue("a", "b", "c", "d", "e")
    assert p.shuffle_queue(random.Random(7)) == ["e", "a", "d", "b", "c"]
    assert p.queue == ["e", "a", "d", "b", "c"]
    q = player()
    q.enqueue("a", "b", "c", "d", "e")
    assert q.shuffle_queue(random.Random(8)) == ["d", "a", "e", "c", "b"]


def test_players_do_not_share_queue_or_history():
    a, b = player(), player()
    a.enqueue("a")
    a.play("c")
    assert b.queue == []
    assert b.history == []
