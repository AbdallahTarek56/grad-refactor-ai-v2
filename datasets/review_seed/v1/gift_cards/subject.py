"""Gift card registry: issuing, redeeming, reloading, freezing and expiry.

Card codes are 16 digits: a 4-digit prefix, an 11-digit serial and a Luhn
check digit. Amounts are integer cents. A card can be used up to and
including its expiry date; after that its balance counts as 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

MIN_LOAD = 500
MAX_BALANCE = 50000
VALID_DAYS = 365


def luhn_check_digit(payload: str) -> int:
    """Return the Luhn check digit for a string of digits ('7992739871' -> 3).

    Raises ValueError if payload is empty or holds a non-digit.
    """
    if not payload or not payload.isdigit():
        raise ValueError("payload must be digits")
    total = 0
    for index, char in enumerate(reversed(payload)):
        digit = int(char)
        if index % 2 == 0:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return (10 - total % 10) % 10


def clean_code(code: str) -> str:
    """Remove spaces and dashes from a code."""
    return code.replace(" ", "").replace("-", "")


def is_valid_code(code: str) -> bool:
    """Return True for 16 digits (after clean_code) whose last digit is the Luhn check digit."""
    digits = clean_code(code)
    if len(digits) != 16 or not digits.isdigit():
        return False
    return luhn_check_digit(digits[:-1]) == int(digits[-1])


def format_code(code: str) -> str:
    """Return a cleaned 16-digit code in groups of four joined by dashes."""
    digits = clean_code(code)
    return "-".join(digits[i:i + 4] for i in range(0, len(digits), 4))


@dataclass
class GiftCard:
    code: str
    balance: int
    expires_on: date
    frozen: bool = False
    history: list[tuple[date, str, int, int]] = field(default_factory=list)

    def is_expired(self, today: date) -> bool:
        """Return True when today is after expires_on."""
        return today > self.expires_on


class GiftCardRegistry:
    """All cards issued under one 4-digit prefix."""

    def __init__(self, prefix: str = "6000") -> None:
        if len(prefix) != 4 or not prefix.isdigit():
            raise ValueError("prefix must be 4 digits")
        self.prefix = prefix
        self.cards: dict[str, GiftCard] = {}
        self._serial = 0

    def issue(self, amount: int, today: date) -> str:
        """Issue a card loaded with amount and return its 16-digit code.

        amount must be within MIN_LOAD..MAX_BALANCE inclusive, otherwise
        ValueError. Serials start at 1; the card expires VALID_DAYS after today.
        """
        if amount < MIN_LOAD or amount > MAX_BALANCE:
            raise ValueError("amount outside the load limits")
        self._serial += 1
        payload = f"{self.prefix}{self._serial:011d}"
        code = payload + str(luhn_check_digit(payload))
        card = GiftCard(code, amount, today + timedelta(days=VALID_DAYS))
        card.history.append((today, "issue", amount, amount))
        self.cards[code] = card
        return code

    def get(self, code: str) -> GiftCard:
        """Return the card for a code (spaces and dashes ignored).

        An invalid code raises ValueError; a valid but unknown code raises KeyError.
        """
        if not is_valid_code(code):
            raise ValueError(f"invalid code {code!r}")
        return self.cards[clean_code(code)]

    def balance(self, code: str, today: date) -> int:
        """Return the usable balance, or 0 once the card has expired."""
        card = self.get(code)
        return 0 if card.is_expired(today) else card.balance

    def _usable(self, code: str, today: date) -> GiftCard:
        card = self.get(code)
        if card.frozen:
            raise PermissionError("card is frozen")
        if card.is_expired(today):
            raise ValueError("card has expired")
        return card

    def redeem(self, code: str, amount: int, today: date) -> int:
        """Charge up to amount to the card and return what was actually charged.

        When the balance is smaller than amount the whole balance is charged
        (the rest is paid another way). A zero balance charges 0 and records
        nothing. amount must be > 0 (ValueError); frozen cards raise
        PermissionError and expired cards ValueError.
        """
        if amount <= 0:
            raise ValueError("amount must be positive")
        card = self._usable(code, today)
        charged = min(amount, card.balance)
        if charged == 0:
            return 0
        card.balance -= charged
        card.history.append((today, "redeem", charged, card.balance))
        return charged

    def reload(self, code: str, amount: int, today: date) -> int:
        """Add amount to the card and return the new balance.

        amount must be >= MIN_LOAD and the new balance may reach but not
        exceed MAX_BALANCE, otherwise ValueError. The expiry moves to today +
        VALID_DAYS when that is later. Frozen or expired cards are refused as
        in redeem().
        """
        card = self._usable(code, today)
        if amount < MIN_LOAD:
            raise ValueError("reload below the minimum")
        if card.balance + amount > MAX_BALANCE:
            raise ValueError("balance would exceed the maximum")
        card.balance += amount
        card.expires_on = max(card.expires_on, today + timedelta(days=VALID_DAYS))
        card.history.append((today, "reload", amount, card.balance))
        return card.balance

    def set_frozen(self, code: str, frozen: bool) -> None:
        """Freeze or unfreeze a card."""
        self.get(code).frozen = frozen

    def liability(self, today: date) -> int:
        """Return the summed balance of all cards not expired on today (frozen ones included)."""
        return sum(card.balance for card in self.cards.values() if not card.is_expired(today))
