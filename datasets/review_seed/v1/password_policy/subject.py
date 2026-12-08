"""Password policy checks, a strength score and display masking."""

from __future__ import annotations

import string
from dataclasses import dataclass

SYMBOLS = frozenset(string.punctuation)


def longest_run(password: str) -> int:
    """Return the length of the longest run of one repeated character (0 for "").

    Comparison is case-sensitive, so "aA" has a longest run of 1.
    """
    best = 0
    current = 0
    previous = None
    for char in password:
        current = current + 1 if char == previous else 1
        previous = char
        best = max(best, current)
    return best


def has_sequence(password: str, length: int = 4) -> bool:
    """Return True if `length` or more consecutive characters step by +1 or -1.

    Only letters (compared lower-case) and digits count, and a run must
    stay within one kind: "abcd", "DCBA", "1234" and "9876" are sequences,
    "xyz0" is not. Raises ValueError when length is below 2.
    """
    if length < 2:
        raise ValueError("length must be at least 2")
    run, direction = 1, 0
    for prev, char in zip(password.lower(), password.lower()[1:]):
        same_kind = (prev.isdigit() and char.isdigit()) or (
            prev in string.ascii_lowercase and char in string.ascii_lowercase
        )
        step = ord(char) - ord(prev) if same_kind else 0
        if step in (1, -1) and (run == 1 or step == direction):
            run += 1
            direction = step
        elif step in (1, -1):
            run, direction = 2, step
        else:
            run, direction = 1, 0
        if run >= length:
            return True
    return False


@dataclass
class PasswordPolicy:
    """Rules a password must satisfy. Lengths are counted in characters."""

    min_length: int = 8
    max_length: int = 64
    require_upper: bool = True
    require_lower: bool = True
    require_digit: bool = True
    require_symbol: bool = False
    max_repeat: int = 3
    banned_words: list[str] | None = None

    def check(self, password: str, username: str | None = None) -> list[str]:
        """Return the broken rules as codes, in this fixed order.

        "too_short" (len < min_length), "too_long" (len > max_length),
        "no_upper", "no_lower", "no_digit", "no_symbol" (only when that
        class is required; symbols are ASCII punctuation), "repeated" (a run
        longer than max_repeat), "sequence" (4+ step-by-one characters),
        "banned_word" (any banned word as a case-insensitive substring),
        "contains_username" (the username, 3+ characters, as a
        case-insensitive substring). An empty list means the password passes.
        """
        problems: list[str] = []
        if len(password) < self.min_length:
            problems.append("too_short")
        if len(password) > self.max_length:
            problems.append("too_long")
        classes = [
            (self.require_upper, str.isupper, "no_upper"),
            (self.require_lower, str.islower, "no_lower"),
            (self.require_digit, str.isdigit, "no_digit"),
            (self.require_symbol, lambda c: c in SYMBOLS, "no_symbol"),
        ]
        for required, test, code in classes:
            if required and not any(test(c) for c in password):
                problems.append(code)
        if longest_run(password) > self.max_repeat:
            problems.append("repeated")
        if has_sequence(password):
            problems.append("sequence")
        lowered = password.lower()
        if any(word.lower() in lowered for word in self.banned_words or [] if word):
            problems.append("banned_word")
        if username and len(username) >= 3 and username.lower() in lowered:
            problems.append("contains_username")
        return problems

    def is_valid(self, password: str, username: str | None = None) -> bool:
        """Return True when check() finds no problems."""
        return not self.check(password, username)


def strength_score(password: str) -> int:
    """Score a password from 0 to 100.

    3 points per character up to 20 characters (max 60), plus 10 for each
    character class present (upper, lower, digit, symbol), minus 20 when it
    contains a sequence, minus 10 when a character repeats more than twice
    in a row. The result is clamped to 0..100.
    """
    score = min(len(password), 20) * 3
    for test in (str.isupper, str.islower, str.isdigit, lambda c: c in SYMBOLS):
        if any(test(c) for c in password):
            score += 10
    if has_sequence(password):
        score -= 20
    if longest_run(password) > 2:
        score -= 10
    return max(0, min(100, score))


def strength_label(score: int) -> str:
    """Map a score to "weak" (< 40), "fair" (40-69), "good" (70-89) or "strong" (90+)."""
    if score < 40:
        return "weak"
    if score < 70:
        return "fair"
    if score < 90:
        return "good"
    return "strong"


def mask(password: str, visible: int = 2) -> str:
    """Replace all but the last `visible` characters with "*".

    A password no longer than `visible` is fully masked. Raises ValueError
    for a negative `visible`.
    """
    if visible < 0:
        raise ValueError("visible must not be negative")
    if len(password) <= visible:
        return "*" * len(password)
    hidden = len(password) - visible
    return "*" * hidden + password[hidden:]
