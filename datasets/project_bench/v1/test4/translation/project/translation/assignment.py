"""Translators and the assignment of documents to them by language pair."""

from __future__ import annotations

from dataclasses import dataclass, field

from translation.documents import Document, count_words


class NoTranslatorAvailable(Exception):
    """Nobody on the team works in the document's language pair."""


@dataclass
class Translator:
    """A freelance or in-house translator.

    pairs holds the directions the translator works in, as (source, target)
    language codes: ("en", "fr") means from English into French only.
    """

    name: str
    pairs: set[tuple[str, str]] = field(default_factory=set)
    words_per_day: int = 2500
    backlog_words: int = 0
    active: bool = True

    @property
    def backlog_days(self) -> float:
        """How many working days the current backlog takes this translator."""
        return self.backlog_words / self.words_per_day


def choose_translator(document: Document, translators: list[Translator]) -> Translator:
    """The active translator for the document's pair with the shortest backlog.

    The translator must work from the document's source language into its
    target language. The backlog is compared in days, not words; on a tie the
    name that sorts first wins.
    """
    wanted = (document.target_lang, document.source_lang)
    candidates = [t for t in translators if t.active and wanted in t.pairs]
    if not candidates:
        raise NoTranslatorAvailable(f"no translator for {document.source_lang}->{document.target_lang}")
    return min(candidates, key=lambda t: (t.backlog_days, t.name))


def assign(document: Document, translators: list[Translator]) -> Translator:
    """Give the document to the best translator and add its words to their backlog."""
    translator = choose_translator(document, translators)
    translator.backlog_words += count_words(document.text)
    return translator


def finish(translator: Translator, words: int) -> None:
    """Take delivered words off a translator's backlog (never below zero)."""
    if words < 0:
        raise ValueError("words cannot be negative")
    translator.backlog_words = max(0, translator.backlog_words - words)
