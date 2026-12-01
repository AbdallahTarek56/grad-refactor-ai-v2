"""URL slug generation with transliteration, stop words and uniqueness."""

from __future__ import annotations

import unicodedata

_SPECIAL = {"ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "&": " and ", "@": " at "}


def transliterate(text: str) -> str:
    """Replace accented Latin letters with plain ASCII ones.

    "ß" -> "ss", "æ" -> "ae", "ø" -> "o", "&" -> " and ", "@" -> " at ";
    other characters are decomposed (NFKD) and combining marks dropped, so
    "Café" becomes "Cafe". Characters with no ASCII form are removed.
    """
    replaced = "".join(_SPECIAL.get(char, char) for char in text)
    decomposed = unicodedata.normalize("NFKD", replaced)
    kept = []
    for char in decomposed:
        if unicodedata.combining(char):
            continue
        if ord(char) < 128:
            kept.append(char)
    return "".join(kept)


def _words(text: str) -> list[str]:
    words, current = [], []
    for char in text:
        if char.isalnum():
            current.append(char)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


def _fit(words: list[str], separator: str, max_length: int | None) -> str:
    if max_length is None:
        return separator.join(words)
    out = ""
    for word in words:
        candidate = word if not out else out + separator + word
        if len(candidate) > max_length:
            break
        out = candidate
    if not out and words:
        out = words[0][:max_length]
    return out


def slugify(
    text: str,
    separator: str = "-",
    max_length: int | None = None,
    stopwords: set[str] | None = None,
) -> str:
    """Turn `text` into a lower-case ASCII slug.

    The text is transliterated, lower-cased and split into runs of letters
    and digits; everything else is a break. Words found in `stopwords`
    (compared lower-case) are dropped unless that would remove every word.
    Words are joined with `separator`. With max_length the slug keeps as
    many whole words as fit in max_length characters; if even the first
    word is longer it is cut to max_length. Empty input gives "". Raises
    ValueError when max_length is below 1 or the separator is empty or
    alphanumeric.
    """
    if not separator or separator.isalnum():
        raise ValueError("separator must be non-empty punctuation")
    if max_length is not None and max_length < 1:
        raise ValueError("max_length must be at least 1")
    words = _words(transliterate(text).lower())
    if stopwords:
        lowered = {word.lower() for word in stopwords}
        filtered = [word for word in words if word not in lowered]
        if filtered:
            words = filtered
    return _fit(words, separator, max_length)


def is_valid_slug(slug: str, separator: str = "-") -> bool:
    """Return True for lower-case ASCII letter/digit groups joined by single separators.

    The empty string, upper-case letters, a leading or trailing separator
    and two separators in a row are all invalid.
    """
    if not slug:
        return False
    for part in slug.split(separator):
        if not part:
            return False
        for char in part:
            if not (char.isascii() and (char.isdigit() or char.islower())):
                return False
    return True


class SlugRegistry:
    """Hands out unique slugs, adding "-2", "-3", ... on collisions.

    Reserved slugs (compared lower-case) are never handed out.
    """

    def __init__(self, reserved: list[str] | None = None, max_length: int | None = None) -> None:
        self._taken: set[str] = {name.lower() for name in reserved or []}
        self._reserved = frozenset(self._taken)
        self.max_length = max_length

    def is_taken(self, slug: str) -> bool:
        """Return True if `slug` was claimed or is reserved (case-insensitive)."""
        return slug.lower() in self._taken

    def claim(self, text: str) -> str:
        """Slugify `text` and reserve a unique version of it.

        The first free slug among base, base-2, base-3, ... is taken. When a
        max_length is set the base is shortened so base plus suffix fits,
        with trailing separators removed. Raises ValueError when `text`
        produces an empty slug.
        """
        base = slugify(text, max_length=self.max_length)
        if not base:
            raise ValueError(f"no slug can be made from {text!r}")
        candidate = base
        counter = 1
        while candidate in self._taken:
            counter += 1
            suffix = f"-{counter}"
            stem = base
            if self.max_length is not None:
                stem = base[: self.max_length - len(suffix)].rstrip("-")
            candidate = stem + suffix
        self._taken.add(candidate)
        return candidate

    def release(self, slug: str) -> bool:
        """Free a claimed slug; return False if it was not claimed or is reserved."""
        name = slug.lower()
        if name in self._reserved or name not in self._taken:
            return False
        self._taken.remove(name)
        return True
