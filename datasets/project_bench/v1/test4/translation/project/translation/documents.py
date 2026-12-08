"""Source documents, word counts and repeated segments."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date

TAG_RE = re.compile(r"<[^>]+>")
SEGMENT_END_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass
class Document:
    """A document received from a client, to translate from source_lang into target_lang."""

    doc_id: str
    client_id: str
    source_lang: str
    target_lang: str
    text: str
    received: date

    @property
    def pair(self) -> tuple[str, str]:
        """The language pair as (source, target)."""
        return (self.source_lang, self.target_lang)


def count_words(text: str) -> int:
    """Number of words in text. Markup tags such as <b> or <br/> are not words."""
    return len(TAG_RE.sub(" ", text).split())


def split_segments(text: str) -> list[str]:
    """Split text into sentence-like segments, dropping empty ones."""
    return [segment.strip() for segment in SEGMENT_END_RE.split(text) if segment.strip()]


def segment_fingerprint(segment: str) -> str:
    """Key of a segment in the translation memory.

    Case and spacing do not matter. The digest only identifies repeated
    text; it protects nothing.
    """
    normalised = " ".join(TAG_RE.sub(" ", segment).lower().split())
    return hashlib.sha1(normalised.encode("utf-8"), usedforsecurity=False).hexdigest()


def repeated_words(text: str) -> int:
    """Words in segments that already appeared earlier in the same text."""
    seen: set[str] = set()
    repeated = 0
    for segment in split_segments(text):
        key = segment_fingerprint(segment)
        if key in seen:
            repeated += count_words(segment)
        else:
            seen.add(key)
    return repeated
