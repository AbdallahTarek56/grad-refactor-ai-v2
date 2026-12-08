"""An index that groups words and phrases by their letters, for anagram lookups."""

from __future__ import annotations

from collections import Counter


def letters_only(text: str) -> str:
    """Lower-case the text and keep only its alphabetic characters.

    "Dirty room!" -> "dirtyroom". Returns "" when no letters remain.
    """
    return "".join(ch for ch in text.lower() if ch.isalpha())


def signature(text: str) -> str:
    """The sorted letters of a word or phrase, ignoring case, spaces and punctuation.

    "Listen" and "Silent" share the signature "eilnst".
    """
    return "".join(sorted(letters_only(text)))


def is_anagram(first: str, second: str) -> bool:
    """True when both texts use the same letters but are not the same letters
    in the same order (so a word is not its own anagram).

    Texts with no letters are never anagrams.
    """
    a, b = letters_only(first), letters_only(second)
    if not a or a == b:
        return False
    return sorted(a) == sorted(b)


def can_spell(word: str, rack: str) -> bool:
    """True if every letter of `word` is available in `rack`, counting repeats.

    Case and non-letters are ignored in both. An empty word can always be spelled.
    """
    need = Counter(letters_only(word))
    have = Counter(letters_only(rack))
    for letter, count in need.items():
        if have[letter] < count:
            return False
    return True


class AnagramIndex:
    """Words grouped by signature; each word is stored once, ignoring case."""

    def __init__(self, words: list[str] | None = None) -> None:
        self.groups: dict[str, list[str]] = {}
        self.size = 0
        for word in words or []:
            self.add(word)

    def add(self, word: str) -> bool:
        """Store a word in its original spelling (surrounding whitespace stripped).

        Returns False and stores nothing for a duplicate (same stripped text
        ignoring case; punctuation counts, so "tinsel!" is not "tinsel") or
        for text without letters.
        """
        cleaned = word.strip()
        key = signature(cleaned)
        if not key:
            return False
        group = self.groups.setdefault(key, [])
        if any(w.lower() == cleaned.lower() for w in group):
            return False
        group.append(cleaned)
        self.size += 1
        return True

    def remove(self, word: str) -> bool:
        """Remove a word (case-insensitive); return False if it was not stored.

        A group that becomes empty is dropped.
        """
        key = signature(word)
        group = self.groups.get(key, [])
        for stored in group:
            if stored.lower() == word.strip().lower():
                group.remove(stored)
                self.size -= 1
                if not group:
                    del self.groups[key]
                return True
        return False

    def anagrams_of(self, word: str) -> list[str]:
        """Stored anagrams of `word`, excluding the word itself, sorted
        case-insensitively. The word need not be stored itself."""
        group = self.groups.get(signature(word), [])
        lowered = word.strip().lower()
        return sorted((w for w in group if w.lower() != lowered), key=str.lower)

    def families(self, min_size: int = 2) -> list[list[str]]:
        """Groups with at least min_size words, largest first.

        Words inside a group are sorted case-insensitively; groups of equal
        size are ordered by their first word.
        """
        chosen = [sorted(g, key=str.lower) for g in self.groups.values() if len(g) >= min_size]
        chosen.sort(key=lambda g: (-len(g), g[0].lower()))
        return chosen

    def spellable(self, rack: str, min_length: int = 1) -> list[str]:
        """Stored words that can be built from the rack's letters.

        Only words with at least min_length letters are returned, longest
        first and then alphabetically (case-insensitive).
        """
        found = [
            w
            for group in self.groups.values()
            for w in group
            if len(letters_only(w)) >= min_length and can_spell(w, rack)
        ]
        return sorted(found, key=lambda w: (-len(letters_only(w)), w.lower()))

    def __len__(self) -> int:
        return self.size
