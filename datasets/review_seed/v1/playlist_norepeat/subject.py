"""Music player queue that will not repeat a song (or artist) within a recent window."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    track_id: str
    title: str
    artist: str
    seconds: int


def parse_duration(text: str) -> int:
    """Parse "m:ss" or "h:mm:ss" into seconds.

    Seconds (and minutes in the three-part form) must be 0..59. Anything else,
    including negative or non-numeric parts, raises ValueError.
    """
    parts = text.strip().split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError(f"bad duration: {text!r}")
    numbers = [int(p) for p in parts]
    if numbers[-1] > 59 or (len(numbers) == 3 and numbers[1] > 59):
        raise ValueError(f"bad duration: {text!r}")
    total = 0
    for number in numbers:
        total = total * 60 + number
    return total


def format_duration(seconds: int) -> str:
    """Format seconds as "m:ss" below one hour and "h:mm:ss" from 3600 on; negative raises ValueError."""
    if seconds < 0:
        raise ValueError("negative duration")
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def artist_key(name: str) -> str:
    """Return an artist key for comparisons: trimmed, case-folded, a leading "the " removed."""
    key = " ".join(name.split()).casefold()
    return key[4:] if key.startswith("the ") else key


class Player:
    """Plays tracks from a queue, refusing recent repeats."""

    def __init__(self, tracks: list[Track] | None = None, window: int = 3, artist_window: int = 0) -> None:
        if window < 0 or artist_window < 0:
            raise ValueError("windows cannot be negative")
        self.library = {t.track_id: t for t in tracks or []}
        self.window = window
        self.artist_window = artist_window
        self.queue: list[str] = []
        self.history: list[str] = []

    def enqueue(self, *track_ids: str) -> int:
        """Append tracks to the queue and return the queue length; an unknown id raises KeyError and adds none."""
        for track_id in track_ids:
            if track_id not in self.library:
                raise KeyError(track_id)
        self.queue.extend(track_ids)
        return len(self.queue)

    def can_play(self, track_id: str) -> bool:
        """Return False when the track is among the last `window` plays, or its artist
        (compared with artist_key) is among the artists of the last `artist_window` plays."""
        track = self.library[track_id]
        recent = self.history[-self.window:] if self.window else []
        if track_id in recent:
            return False
        if self.artist_window:
            recent_artists = {artist_key(self.library[t].artist) for t in self.history[-self.artist_window:]}
            if artist_key(track.artist) in recent_artists:
                return False
        return True

    def play(self, track_id: str) -> Track:
        """Play a track now and add it to the history; ValueError when can_play is False, KeyError if unknown."""
        if not self.can_play(track_id):
            raise ValueError(f"{track_id} was played too recently")
        self.history.append(track_id)
        return self.library[track_id]

    def next_track(self) -> Track | None:
        """Play and remove the first queued track that may be played; skipped tracks keep their place.

        Returns None (queue unchanged) when no queued track is allowed.
        """
        for position, track_id in enumerate(self.queue):
            if self.can_play(track_id):
                del self.queue[position]
                return self.play(track_id)
        return None

    def play_counts(self) -> list[tuple[str, int]]:
        """Return (track id, plays) for every played track, most played first, ties by id."""
        counts: dict[str, int] = {}
        for track_id in self.history:
            counts[track_id] = counts.get(track_id, 0) + 1
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))

    def queue_seconds(self) -> int:
        """Return the total length in seconds of everything still queued."""
        return sum(self.library[t].seconds for t in self.queue)

    def shuffle_queue(self, rng: random.Random) -> list[str]:
        """Shuffle the queue in place with the given random generator and return a copy of it."""
        rng.shuffle(self.queue)
        return list(self.queue)
