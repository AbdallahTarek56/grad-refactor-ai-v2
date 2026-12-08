"""Expanding acronyms in text from a glossary, and building acronyms from phrases."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"\b([A-Z][A-Z0-9]*)(s?)\b")
_SMALL_WORDS = frozenset({"a", "an", "and", "for", "in", "of", "on", "the", "to"})


def _is_acronym(token: str, min_length: int) -> bool:
    return len(token) >= min_length and token.isupper() and any(c.isalpha() for c in token)


class Glossary:
    """Acronym -> expansions. Acronyms are stored upper-case."""

    def __init__(self) -> None:
        self._entries: dict[str, list[str]] = {}

    def __len__(self) -> int:
        return len(self._entries)

    def add(self, acronym: str, expansion: str) -> bool:
        """Register `expansion` for `acronym`; return True if it was new.

        The acronym is stripped and upper-cased and must be 2 to 10 letters
        or digits (at least one letter). The expansion is stripped and must
        not be empty. Adding an expansion that is already listed for the
        acronym (compared case-insensitively) changes nothing and returns
        False. Raises ValueError for an invalid acronym or empty expansion.
        """
        key = acronym.strip().upper()
        if not (2 <= len(key) <= 10) or not key.isalnum() or not any(c.isalpha() for c in key):
            raise ValueError(f"invalid acronym {acronym!r}")
        text = expansion.strip()
        if not text:
            raise ValueError("expansion must not be empty")
        known = self._entries.setdefault(key, [])
        if any(existing.lower() == text.lower() for existing in known):
            return False
        known.append(text)
        return True

    def lookup(self, acronym: str) -> list[str]:
        """Return a copy of the expansions for `acronym` (any case), [] if unknown."""
        return list(self._entries.get(acronym.strip().upper(), []))

    def expand_text(self, text: str, first_only: bool = True) -> str:
        """Expand known acronyms written in upper case as whole words.

        "API" becomes "Application Programming Interface (API)" using the
        acronym's first expansion. A plural with a lower-case "s" ("APIs")
        becomes "...Interfaces (APIs)". Lower- or mixed-case words are not
        touched. With first_only=True only the first occurrence of each
        acronym (singular or plural) is expanded; later ones stay as they are.
        """
        seen: set[str] = set()

        def replace(match: re.Match[str]) -> str:
            word, plural = match.group(1), match.group(2)
            expansions = self._entries.get(word)
            if not expansions or (first_only and word in seen):
                return match.group(0)
            seen.add(word)
            return f"{expansions[0]}{plural} ({word}{plural})"

        return _TOKEN.sub(replace, text)

    def unknown_in(self, text: str) -> list[str]:
        """Return acronyms found in `text` that are not in the glossary.

        Uses find_acronyms (minimum length 2), keeping first-appearance order.
        """
        return [token for token in find_acronyms(text) if token not in self._entries]


def find_acronyms(text: str, min_length: int = 2) -> list[str]:
    """Return the distinct upper-case tokens of `text` in first-appearance order.

    A token is a run of upper-case letters and digits that starts with a
    letter, is at least `min_length` long and stands as a whole word; a
    trailing lower-case "s" is allowed and not included ("APIs" -> "API").
    """
    found: list[str] = []
    for match in _TOKEN.finditer(text):
        token = match.group(1)
        if _is_acronym(token, min_length) and token not in found:
            found.append(token)
    return found


def abbreviate(phrase: str) -> str:
    """Build an acronym from the initials of a phrase.

    Words are split on spaces and hyphens. Small words (a, an, and, for,
    in, of, on, the, to; any case) are skipped unless they are the first
    word; hyphen parts count as separate words. Initials are upper-cased.
    "Department of Motor Vehicles" gives "DMV" and "The point-of-sale
    terminal" gives "TPST". Empty input gives "".
    """
    initials = []
    words = [part for part in re.split(r"[\s\-]+", phrase.strip()) if part]
    for index, word in enumerate(words):
        if index > 0 and word.lower() in _SMALL_WORDS:
            continue
        initials.append(word[0].upper())
    return "".join(initials)


def load_glossary(lines: list[str], glossary: Glossary | None = None) -> Glossary:
    """Read "ACR = expansion" or "ACR: expansion" lines into a glossary.

    Blank lines and lines starting with "#" are skipped. When `glossary` is
    given it is filled and returned, otherwise a new one is created. Raises
    ValueError naming the 1-based line number for a line without a
    separator or with an invalid entry.
    """
    target = glossary if glossary is not None else Glossary()
    for number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([^=:]+)[=:](.*)$", line)
        if match is None:
            raise ValueError(f"line {number}: expected 'ACR = expansion'")
        try:
            target.add(match.group(1), match.group(2))
        except ValueError as error:
            raise ValueError(f"line {number}: {error}") from None
    return target
