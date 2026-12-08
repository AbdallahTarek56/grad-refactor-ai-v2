"""Normalizing email addresses so that duplicates can be detected."""

from __future__ import annotations

import string

DOMAIN_ALIASES = {"googlemail.com": "gmail.com", "hotmail.co.uk": "outlook.com"}
DOT_INSENSITIVE = frozenset({"gmail.com"})
PLUS_TAG_PROVIDERS = frozenset({"gmail.com", "outlook.com", "hotmail.com", "icloud.com"})
DASH_TAG_PROVIDERS = frozenset({"yahoo.com"})
_LOCAL_CHARS = set(string.ascii_letters + string.digits + "!#$%&'*+/=?^_`{|}~.-")
_LABEL_CHARS = set(string.ascii_lowercase + string.digits + "-")


def split_address(address: str) -> tuple[str, str]:
    """Split "local@domain" into its two parts after stripping spaces.

    Raises ValueError unless there is exactly one "@" with text on both sides.
    """
    text = address.strip()
    if text.count("@") != 1:
        raise ValueError(f"expected exactly one '@' in {address!r}")
    local, domain = text.split("@")
    if not local or not domain:
        raise ValueError(f"empty local part or domain in {address!r}")
    return local, domain


def is_valid_local(local: str) -> bool:
    """Check a local part: 1-64 characters from the allowed ASCII set.

    Letters, digits and !#$%&'*+/=?^_`{|}~.- are allowed. A dot may not
    start or end the local part, and two dots may not be adjacent.
    """
    if not 1 <= len(local) <= 64:
        return False
    if any(char not in _LOCAL_CHARS for char in local):
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    return True


def normalize_domain(domain: str) -> str:
    """Lower-case a domain, drop one trailing dot and apply DOMAIN_ALIASES.

    The domain needs at least two labels; each label is 1-63 characters of
    a-z, 0-9 or "-" and may not start or end with "-". Raises ValueError
    otherwise.
    """
    name = domain.strip().lower()
    if name.endswith("."):
        name = name[:-1]
    labels = name.split(".")
    if len(labels) < 2:
        raise ValueError(f"domain needs a dot: {domain!r}")
    for label in labels:
        if not 1 <= len(label) <= 63:
            raise ValueError(f"bad label length in {domain!r}")
        if any(char not in _LABEL_CHARS for char in label):
            raise ValueError(f"bad character in {domain!r}")
        if label[0] == "-" or label[-1] == "-":
            raise ValueError(f"label may not start or end with '-' in {domain!r}")
    return DOMAIN_ALIASES.get(name, name)


def normalize_email(address: str, provider_rules: bool = True) -> str:
    """Return a canonical "local@domain" form of `address`.

    The domain goes through normalize_domain and the local part is
    lower-cased. With provider_rules: a "+tag" suffix is removed for
    PLUS_TAG_PROVIDERS, a "-tag" suffix for DASH_TAG_PROVIDERS (from the
    first separator on), and dots are removed for DOT_INSENSITIVE domains.
    Raises ValueError for an invalid address or when nothing is left of the
    local part.
    """
    local, domain = split_address(address)
    if not is_valid_local(local):
        raise ValueError(f"invalid local part {local!r}")
    domain = normalize_domain(domain)
    local = local.lower()
    if provider_rules:
        if domain in PLUS_TAG_PROVIDERS:
            local = local.split("+", 1)[0]
        elif domain in DASH_TAG_PROVIDERS:
            local = local.split("-", 1)[0]
        if domain in DOT_INSENSITIVE:
            local = local.replace(".", "")
    if not local:
        raise ValueError(f"nothing left of the local part of {address!r}")
    return f"{local}@{domain}"


def mask_email(address: str) -> str:
    """Hide most of the local part: "john.doe@x.com" -> "j******e@x.com".

    The first and last characters stay and the rest become "*" (one per
    character). Local parts of 1 or 2 characters show the first character
    followed by a single "*". The domain is shown as written.
    """
    local, domain = split_address(address)
    if len(local) <= 2:
        return f"{local[0]}*@{domain}"
    return f"{local[0]}{'*' * (len(local) - 2)}{local[-1]}@{domain}"


class DuplicateEmailError(ValueError):
    """Raised when a second account would use the same canonical address."""


class EmailRegistry:
    """Tracks which account owns each canonical address."""

    def __init__(self) -> None:
        self._owners: dict[str, str] = {}

    def register(self, address: str, account: str) -> str:
        """Record `account` as the owner of `address` and return the canonical form.

        Raises DuplicateEmailError when another account already owns the
        same canonical address; registering it again for the same account
        is allowed and changes nothing.
        """
        canonical = normalize_email(address)
        owner = self._owners.get(canonical)
        if owner is not None and owner != account:
            raise DuplicateEmailError(f"{canonical} already belongs to {owner}")
        self._owners[canonical] = account
        return canonical

    def owner_of(self, address: str) -> str | None:
        """Return the account owning the address (after normalizing), or None.

        Returns None as well for an address that cannot be normalized.
        """
        try:
            return self._owners.get(normalize_email(address))
        except ValueError:
            return None

    def count_by_domain(self) -> list[tuple[str, int]]:
        """Return (domain, count) pairs, most addresses first, ties by domain name."""
        counts: dict[str, int] = {}
        for canonical in self._owners:
            domain = canonical.rsplit("@", 1)[1]
            counts[domain] = counts.get(domain, 0) + 1
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))
