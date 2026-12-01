"""Quotes for a document: per-word rate by pair, repetitions, rush and discounts.

Amounts are in euro cents.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from translation.clients import Client
from translation.documents import Document, repeated_words

# Cents per new word, by (source, target) pair.
RATES_CENTS: dict[tuple[str, str], int] = {
    ("en", "fr"): 12,
    ("fr", "en"): 11,
    ("en", "de"): 13,
    ("de", "en"): 12,
    ("en", "ar"): 15,
    ("ar", "en"): 14,
}
DEFAULT_RATE_CENTS = 16
REPETITION_RATE_PERCENT = 30
RUSH_SURCHARGE_PERCENT = 50
MINIMUM_FEE_CENTS = 3500


@dataclass(frozen=True)
class Quote:
    """The price offered for one document."""

    doc_id: str
    client_id: str
    words: int
    repeated: int
    rush: bool
    net: int
    discount: int
    total: int


def _billable_words(text: str) -> int:
    plain = re.sub(r"<[^>]+>", " ", text)
    return len(plain.split())


def is_rush(words: int, days_available: int) -> bool:
    """A job is rush when the client allows fewer business days than 2500 words a day needs."""
    return days_available < math.ceil(words / 2500)


def price_words(words: int, repeated: int, rate: int) -> int:
    """New words at the full rate, repeated words at REPETITION_RATE_PERCENT of it.

    The repetition part is rounded down to whole cents.
    """
    new_words = words - repeated
    return new_words * rate + repeated * rate * REPETITION_RATE_PERCENT // 100


def quote_document(document: Document, client: Client, days_available: int) -> Quote:
    """Quote a document for a client who needs it within days_available business days.

    Rush jobs cost RUSH_SURCHARGE_PERCENT more. The client's discount comes
    off after the surcharge, and no quote is below MINIMUM_FEE_CENTS.
    """
    words = _billable_words(document.text)
    repeated = repeated_words(document.text)
    rate = RATES_CENTS.get(document.pair, DEFAULT_RATE_CENTS)
    net = price_words(words, repeated, rate)
    rush = is_rush(words, days_available)
    if rush:
        net += net * RUSH_SURCHARGE_PERCENT // 100
    discount = net * client.discount_percent // 100
    total = max(net - discount, MINIMUM_FEE_CENTS)
    return Quote(document.doc_id, client.client_id, words, repeated, rush, net, discount, total)
