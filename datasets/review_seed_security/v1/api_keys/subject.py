"""API keys for a developer portal, kept in sqlite.

A key looks like "pk_<id>_<secret>". The id (ID_BYTES random bytes as hex)
is stored in clear text to find the row; the secret (secrets.token_urlsafe)
is shown once and only its SHA-256 is stored. Every key carries one or more
scopes from ALLOWED_SCOPES, expires KEY_TTL after it was issued (it still
works at the expiry moment) and can be revoked by its owner. An owner has at
most MAX_KEYS_PER_OWNER live keys. A malformed key, an unknown id and a wrong
secret all give the same ValueError so callers cannot probe for ids.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

KEY_PREFIX = "pk"
ID_BYTES = 4
SECRET_BYTES = 32
KEY_TTL = timedelta(days=90)
MAX_KEYS_PER_OWNER = 5
MAX_LABEL = 60
ALLOWED_SCOPES = ("read", "write", "billing", "admin")

SCHEMA = """
CREATE TABLE api_keys (
    key_id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    label TEXT NOT NULL,
    secret_hash TEXT NOT NULL,
    scopes TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    last_used TEXT
);
"""


def split_key(key: str) -> tuple[str, str]:
    """Split "pk_<id>_<secret>" into (id, secret).

    Raises ValueError when the prefix is wrong or the id or secret is missing.
    """
    prefix, _, rest = key.strip().partition("_")
    key_id, _, secret = rest.partition("_")
    if prefix != KEY_PREFIX or len(key_id) != ID_BYTES * 2:
        raise ValueError("invalid api key")
    if not secret:
        raise ValueError("invalid api key")
    return key_id, secret


def hash_secret(secret: str) -> str:
    """Return the hex SHA-256 of a key secret."""
    return hashlib.sha256(secret.encode()).hexdigest()


@dataclass
class ApiKey:
    key_id: str
    owner: str
    label: str
    scopes: tuple[str, ...]
    expires_at: datetime
    revoked: bool
    last_used: datetime | None = None


class ApiKeyStore:
    """Issues, checks and revokes API keys."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def _load(self, key_id: str) -> tuple[ApiKey, str] | None:
        row = self.conn.execute(
            "SELECT key_id, owner, label, scopes, expires_at, revoked, last_used, secret_hash FROM api_keys WHERE key_id = ?",
            (key_id,),
        ).fetchone()
        if row is None:
            return None
        used = datetime.fromisoformat(row[6]) if row[6] else None
        record = ApiKey(row[0], row[1], row[2], tuple(row[3].split()),
                        datetime.fromisoformat(row[4]), bool(row[5]), used)
        return record, row[7]

    def live_count(self, owner: str, now: datetime) -> int:
        """Return how many unrevoked keys of owner have not expired at now."""
        stamp = now.isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM api_keys WHERE owner = ? AND revoked = 0 AND expires_at >= ?",
            (owner, stamp),
        ).fetchone()
        return row[0]

    def issue(self, owner: str, label: str, scopes: list[str], now: datetime) -> str:
        """Create a key for owner and return it in full; this is the only time it is shown.

        Raises ValueError for an empty label or one longer than MAX_LABEL, no
        scopes, a scope not in ALLOWED_SCOPES, or when owner already has
        MAX_KEYS_PER_OWNER live keys.
        """
        if not label.strip() or len(label) > MAX_LABEL:
            raise ValueError("label is empty or too long")
        if not scopes:
            raise ValueError("a key needs at least one scope")
        for scope in scopes:
            if scope not in ALLOWED_SCOPES:
                raise ValueError(f"unknown scope {scope!r}")
        if self.live_count(owner, now) >= MAX_KEYS_PER_OWNER:
            raise ValueError(f"{owner} already has {MAX_KEYS_PER_OWNER} live keys")
        key_id, secret = secrets.token_hex(ID_BYTES), secrets.token_urlsafe(SECRET_BYTES)
        digest, scope_text = hash_secret(secret), " ".join(sorted(set(scopes)))
        stamp = (now + KEY_TTL).isoformat()
        self.conn.execute(
            "INSERT INTO api_keys (key_id, owner, label, secret_hash, scopes, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (key_id, owner, label, digest, scope_text, stamp),
        )
        return f"{KEY_PREFIX}_{key_id}_{secret}"

    def verify(self, key: str, now: datetime) -> ApiKey:
        """Return the record of a valid key.

        Raises ValueError for a malformed key, an unknown id or a wrong secret,
        and PermissionError for a revoked key or one past its expiry.
        """
        key_id, secret = split_key(key)
        found = self._load(key_id)
        if found is None:
            raise ValueError("invalid api key")
        record, stored_hash = found
        if not hmac.compare_digest(hash_secret(secret), stored_hash):
            raise ValueError("invalid api key")
        if record.revoked:
            raise PermissionError("api key was revoked")
        if now > record.expires_at:
            raise PermissionError("api key has expired")
        return record

    def authorize(self, key: str, scope: str, now: datetime) -> ApiKey:
        """Check that key is valid and grants scope, record the use and return the record.

        Errors as in verify, plus PermissionError when scope is not granted.
        """
        record = self.verify(key, now)
        if scope not in record.scopes:
            raise PermissionError(f"key {record.key_id} lacks the {scope!r} scope")
        stamp, key_id = now.isoformat(), record.key_id
        self.conn.execute("UPDATE api_keys SET last_used = ? WHERE key_id = ?", (stamp, key_id))
        record.last_used = now
        return record

    def revoke(self, owner: str, key_id: str) -> None:
        """Revoke one of owner's keys.

        Raises KeyError for an unknown id and PermissionError when the key
        belongs to someone else.
        """
        found = self._load(key_id)
        if found is None:
            raise KeyError(key_id)
        if found[0].owner != owner:
            raise PermissionError("only the owner can revoke a key")
        self.conn.execute("UPDATE api_keys SET revoked = 1 WHERE key_id = ?", (key_id,))

    def keys_for(self, owner: str) -> list[ApiKey]:
        """Return all keys of owner (revoked ones included), ordered by label then id."""
        rows = self.conn.execute(
            "SELECT key_id FROM api_keys WHERE owner = ? ORDER BY label, key_id", (owner,)
        ).fetchall()
        return [self._load(row[0])[0] for row in rows]
