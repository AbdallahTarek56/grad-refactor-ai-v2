"""Delivery deadlines, counted in business days."""

from __future__ import annotations

import math
from datetime import date, timedelta

PROOFREADING_DAYS = 1
NO_HOLIDAYS: frozenset[date] = frozenset()


def is_business_day(day: date, holidays: frozenset[date] = NO_HOLIDAYS) -> bool:
    """Monday to Friday, except the given public holidays."""
    return day.weekday() < 5 and day not in holidays


def add_business_days(start: date, days: int, holidays: frozenset[date] = NO_HOLIDAYS) -> date:
    """The date that is `days` business days after start; start itself is not counted."""
    if days < 0:
        raise ValueError("days cannot be negative")
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if is_business_day(current, holidays):
            remaining -= 1
    return current


def translation_days(words: int, words_per_day: int) -> int:
    """Whole business days needed to translate `words`; at least one."""
    if words_per_day <= 0:
        raise ValueError("words_per_day must be positive")
    return max(1, math.ceil(words / words_per_day))


def delivery_date(
    received: date,
    words: int,
    rush: bool = False,
    holidays: frozenset[date] = NO_HOLIDAYS,
) -> date:
    """Date promised to the client for a document received on `received`.

    Normal jobs are translated at 2500 words a business day and then get
    PROOFREADING_DAYS of proofreading. Rush jobs are split between two
    translators (twice the pace) and are proofread the same day.
    """
    if rush:
        return add_business_days(received, translation_days(words, 2 * 2500), holidays)
    days = translation_days(words, 2500) + PROOFREADING_DAYS
    return add_business_days(received, days, holidays)
