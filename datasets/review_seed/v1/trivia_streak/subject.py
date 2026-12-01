"""Trivia quiz scoring with answer normalization, streak and speed bonuses."""

from __future__ import annotations

import string
from dataclasses import dataclass

TIME_LIMIT = 30
FAST_SECONDS = 5
FAST_BONUS = 5
STREAK_STEP = 10
STREAK_CAP = 50
ARTICLES = ("the ", "a ", "an ")


def normalize_answer(text: str) -> str:
    """Canonical form of an answer for comparison.

    Lower-cases, drops punctuation, collapses runs of whitespace to one
    space, trims, and then removes one leading article ("the", "a", "an").
    "  The  Beatles! " -> "beatles". Digits are kept.
    """
    lowered = text.lower()
    kept = "".join(ch for ch in lowered if ch not in string.punctuation)
    collapsed = " ".join(kept.split())
    for article in ARTICLES:
        if collapsed.startswith(article):
            return collapsed[len(article):]
    return collapsed


def streak_bonus(streak: int) -> int:
    """Bonus for the n-th correct answer in a row: 10 * (n - 1), at most 50.

    Streaks below 2 earn 0.
    """
    if streak < 2:
        return 0
    return min(STREAK_STEP * (streak - 1), STREAK_CAP)


@dataclass
class Question:
    prompt: str
    answer: str
    points: int = 100
    alternatives: tuple[str, ...] = ()
    category: str = "general"

    def accepts(self, given: str) -> bool:
        """True if the normalized answer matches the answer or an alternative.

        An answer that normalizes to "" is never accepted.
        """
        cleaned = normalize_answer(given)
        if not cleaned:
            return False
        valid = {normalize_answer(a) for a in (self.answer, *self.alternatives)}
        return cleaned in valid


class QuizSession:
    """One player working through a list of questions in order."""

    def __init__(self, player: str, questions: list[Question]) -> None:
        self.player = player
        self.questions = list(questions)
        self.position = 0
        self.score = 0
        self.streak = 0
        self.best_streak = 0
        self.answered = 0
        self.correct = 0
        self.points_by_category: dict[str, int] = {}

    def current(self) -> Question | None:
        """The question waiting for an answer, or None once all are done."""
        if self.position >= len(self.questions):
            return None
        return self.questions[self.position]

    def submit(self, given: str, seconds: float) -> int:
        """Answer the current question and return the points awarded.

        The answer counts only if accepted and given within 30 seconds (30
        itself is in time). A correct answer earns the question's points,
        plus streak_bonus of the new streak, plus 5 when answered within 5
        seconds (inclusive). A wrong or late answer earns 0 and resets the
        streak. Raises ValueError when the quiz is over or seconds < 0.
        """
        question = self.current()
        if question is None:
            raise ValueError("no questions left")
        if seconds < 0:
            raise ValueError("seconds cannot be negative")
        self.position += 1
        self.answered += 1
        if seconds > TIME_LIMIT or not question.accepts(given):
            self.streak = 0
            return 0
        self.correct += 1
        self.streak += 1
        self.best_streak = max(self.best_streak, self.streak)
        awarded = question.points + streak_bonus(self.streak)
        if seconds <= FAST_SECONDS:
            awarded += FAST_BONUS
        self.score += awarded
        category = question.category
        self.points_by_category[category] = self.points_by_category.get(category, 0) + awarded
        return awarded

    def skip(self) -> None:
        """Pass on the current question: no points, streak reset, not counted
        as answered. Raises ValueError when the quiz is over."""
        if self.current() is None:
            raise ValueError("no questions left")
        self.position += 1
        self.streak = 0

    def accuracy(self) -> float:
        """Percent of answered questions that were correct, 1 decimal; 0.0 if none."""
        if self.answered == 0:
            return 0.0
        return round(100 * self.correct / self.answered, 1)


def leaderboard(sessions: list[QuizSession]) -> list[tuple[str, int]]:
    """(player, score) pairs ordered by score descending.

    Ties go to the longer best streak, then to the player name in
    case-insensitive alphabetical order.
    """
    ordered = sorted(
        sessions,
        key=lambda s: (-s.score, -s.best_streak, s.player.casefold()),
    )
    return [(s.player, s.score) for s in ordered]
