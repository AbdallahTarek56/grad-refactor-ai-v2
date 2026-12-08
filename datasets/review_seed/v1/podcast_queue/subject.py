"""Podcast episode queue that remembers where you stopped in each episode."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

FINISHED_TAIL_SECONDS = 30
RESUME_REWIND_SECONDS = 5
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)


@dataclass(frozen=True)
class Episode:
    episode_id: str
    show: str
    title: str
    duration: int  # seconds
    published: datetime


def is_finished(position: int, duration: int) -> bool:
    """Return True when the position is within the last 30 seconds of the episode (inclusive) or past it."""
    return position >= duration - FINISHED_TAIL_SECONDS


def remaining_seconds(position: int, duration: int, speed: float = 1.0) -> int:
    """Return listening time left at a playback speed, rounded up to whole seconds.

    speed must be one of SPEEDS, otherwise ValueError. A position past the end
    gives 0.
    """
    if speed not in SPEEDS:
        raise ValueError(f"unsupported speed: {speed}")
    left = max(0, duration - position)
    return math.ceil(left / speed)


def format_remaining(seconds: int) -> str:
    """Return "Xh Ym left" from one hour on, "Ym left" from one minute, "<1m left" for 1-59 s and "done" for 0.

    Minutes are whole minutes rounded down. Negative input raises ValueError.
    """
    if seconds < 0:
        raise ValueError("negative time")
    if seconds == 0:
        return "done"
    if seconds < 60:
        return "<1m left"
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours}h {minutes}m left" if hours else f"{minutes}m left"


class PodcastQueue:
    """Episodes waiting to be heard, with saved playback positions in seconds."""

    def __init__(self) -> None:
        self.episodes: dict[str, Episode] = {}
        self.order: list[str] = []
        self.positions: dict[str, int] = {}
        self.finished: list[str] = []

    def add(self, episode: Episode, front: bool = False) -> int:
        """Queue an episode at the end (or front) and return the queue length.

        An episode already queued or already finished raises ValueError.
        """
        if episode.episode_id in self.episodes or episode.episode_id in self.finished:
            raise ValueError(f"{episode.episode_id} already known")
        self.episodes[episode.episode_id] = episode
        if front:
            self.order.insert(0, episode.episode_id)
        else:
            self.order.append(episode.episode_id)
        return len(self.order)

    def save_position(self, episode_id: str, position: int) -> bool:
        """Store the playback position, clamped to 0..duration, and return True if the episode got finished.

        A finished episode leaves the queue and its position is forgotten.
        Unknown ids raise KeyError.
        """
        episode = self.episodes[episode_id]
        position = min(max(position, 0), episode.duration)
        if is_finished(position, episode.duration):
            self.order.remove(episode_id)
            del self.episodes[episode_id]
            self.positions.pop(episode_id, None)
            self.finished.append(episode_id)
            return True
        self.positions[episode_id] = position
        return False

    def resume_point(self, episode_id: str) -> int:
        """Return where playback restarts: the saved position minus 5 seconds, never below 0 (0 if none saved)."""
        if episode_id not in self.episodes:
            raise KeyError(episode_id)
        return max(0, self.positions.get(episode_id, 0) - RESUME_REWIND_SECONDS)

    def progress_pct(self, episode_id: str) -> int:
        """Return the saved position as a whole percent of the duration, rounded down."""
        episode = self.episodes[episode_id]
        return self.positions.get(episode_id, 0) * 100 // episode.duration

    def sort_by_published(self, newest_first: bool = False) -> list[str]:
        """Reorder the queue by publish time (oldest first unless newest_first), ties by id, and return it."""
        self.order.sort(key=lambda i: (self.episodes[i].published, i))
        if newest_first:
            self.order.sort(key=lambda i: self.episodes[i].published, reverse=True)
        return list(self.order)

    def in_progress(self) -> list[str]:
        """Return queued episodes with a saved position above 0, highest progress first, ties by queue order."""
        started = [i for i in self.order if self.positions.get(i, 0) > 0]
        return sorted(started, key=lambda i: -self.progress_pct(i))

    def total_remaining(self, speed: float = 1.0) -> int:
        """Return seconds needed to finish the whole queue at a speed (each episode rounded up separately)."""
        return sum(
            remaining_seconds(self.positions.get(i, 0), self.episodes[i].duration, speed)
            for i in self.order
        )
