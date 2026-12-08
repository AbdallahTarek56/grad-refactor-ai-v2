"""Agency clients and their commercial terms."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_TERMS_DAYS = 30
MAX_DISCOUNT_PERCENT = 25


@dataclass
class Client:
    """A customer of the agency.

    payment_terms_days is how long after the invoice date the client has to
    pay; discount_percent is a negotiated discount on every quote.
    """

    client_id: str
    name: str
    email: str
    payment_terms_days: int = DEFAULT_TERMS_DAYS
    discount_percent: int = 0
    vat_exempt: bool = False

    def __post_init__(self) -> None:
        if self.payment_terms_days < 0:
            raise ValueError("payment terms cannot be negative")
        if not 0 <= self.discount_percent <= MAX_DISCOUNT_PERCENT:
            raise ValueError(f"discount must be 0 to {MAX_DISCOUNT_PERCENT} percent")
        if "@" not in self.email:
            raise ValueError(f"invalid email address {self.email!r}")
