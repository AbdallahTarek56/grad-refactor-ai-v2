"""Signed webhooks: subscriptions, outgoing deliveries and incoming checks.

A subscriber registers an https URL and the event types it wants (from
ALLOWED_EVENTS) and receives a secret of SECRET_BYTES random bytes in hex.
Every delivery carries a JSON body and the header
"Webhook-Signature: t=<unix seconds>,v1=<hex>", where the hex is the
HMAC-SHA256 of "<t>.<body>" under the secret. A receiver accepts a delivery
only when the body is at most MAX_BODY_BYTES, the timestamp is within
TOLERANCE_SECONDS of its own clock, the signature matches, the body is a
JSON object with a known "type", and its "id" has not been seen before.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlsplit

SECRET_BYTES = 32
DELIVERY_ID_BYTES = 12
MAX_BODY_BYTES = 65_536
TOLERANCE_SECONDS = 300
MAX_SEEN_IDS = 10_000
SIGNATURE_HEADER = "Webhook-Signature"
ALLOWED_EVENTS = frozenset({"order.created", "order.paid", "order.refunded", "customer.deleted"})
ALLOWED_SCHEMES = ("https",)


@dataclass
class Subscription:
    url: str
    events: frozenset[str]
    secret: str


@dataclass
class Event:
    id: str
    type: str
    data: dict


def compute_signature(secret: str, timestamp: int, body: bytes) -> str:
    """Return the HMAC-SHA256 hex digest of b"<timestamp>." + body under secret."""
    message = str(timestamp).encode("ascii") + b"." + body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def parse_signature_header(header: str) -> tuple[int, str]:
    """Return (timestamp, signature) from "t=<int>,v1=<hex>".

    Raises ValueError when either part is missing or the timestamp is not
    an integer.
    """
    fields = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    if "t" not in fields or "v1" not in fields:
        raise ValueError("signature header is incomplete")
    if not fields["t"].isascii() or not fields["t"].isdigit():
        raise ValueError("signature timestamp is not a number")
    return int(fields["t"]), fields["v1"]


def _check_event_type(event_type: object) -> str:
    if not isinstance(event_type, str) or event_type not in ALLOWED_EVENTS:
        raise ValueError(f"unknown event type {event_type!r}")
    return event_type


class WebhookSender:
    """Subscriptions and outgoing deliveries of one application."""

    def __init__(self) -> None:
        self.subscriptions: list[Subscription] = []

    def subscribe(self, url: str, events: set[str]) -> Subscription:
        """Register url for events and return the subscription with a new secret.

        Raises ValueError for a non-https URL, a URL without a host, no
        events, or an event type outside ALLOWED_EVENTS.
        """
        parts = urlsplit(url)
        if parts.scheme not in ALLOWED_SCHEMES:
            raise ValueError("webhook URLs must use https")
        if not parts.hostname:
            raise ValueError("webhook URL has no host")
        if not events:
            raise ValueError("subscribe to at least one event")
        for event_type in events:
            _check_event_type(event_type)
        subscription = Subscription(url, frozenset(events), secrets.token_hex(SECRET_BYTES))
        self.subscriptions.append(subscription)
        return subscription

    def build_deliveries(self, event_type: str, data: dict, now: int) -> list[tuple[str, dict, bytes]]:
        """Return (url, headers, body) for every subscription to event_type.

        All deliveries share one random event id. Raises ValueError for an
        unknown event type or a body larger than MAX_BODY_BYTES.
        """
        _check_event_type(event_type)
        event_id = "evt_" + secrets.token_hex(DELIVERY_ID_BYTES)
        body = json.dumps({"id": event_id, "type": event_type, "data": data}, sort_keys=True).encode("utf-8")
        if len(body) > MAX_BODY_BYTES:
            raise ValueError("event payload is too large")
        deliveries = []
        for sub in self.subscriptions:
            if event_type in sub.events:
                signature = compute_signature(sub.secret, now, body)
                headers = {"Content-Type": "application/json", SIGNATURE_HEADER: f"t={now},v1={signature}"}
                deliveries.append((sub.url, headers, body))
        return deliveries


@dataclass
class WebhookReceiver:
    """Checks deliveries signed with one shared secret."""

    secret: str
    seen_ids: list[str] = field(default_factory=list)

    def verify(self, headers: dict, body: bytes, now: int) -> None:
        """Check size, timestamp and signature of a delivery.

        Raises ValueError for an oversized body, a missing or malformed
        header or a stale timestamp, and PermissionError for a wrong signature.
        """
        if len(body) > MAX_BODY_BYTES:
            raise ValueError("webhook body is too large")
        if SIGNATURE_HEADER not in headers:
            raise ValueError("webhook is not signed")
        timestamp, signature = parse_signature_header(headers[SIGNATURE_HEADER])
        if abs(now - timestamp) > TOLERANCE_SECONDS:
            raise ValueError("webhook timestamp is outside the tolerance")
        expected = compute_signature(self.secret, timestamp, body)
        if not signature.isascii() or not hmac.compare_digest(expected, signature):
            raise PermissionError("webhook signature does not match")

    def receive(self, headers: dict, body: bytes, now: int) -> Event:
        """Verify a delivery and return its event.

        Errors of verify(), plus ValueError when the body is not a JSON
        object with a string "id", a known "type" and an object "data", or
        when the id was already received (a replay).
        """
        self.verify(headers, body, now)
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("webhook body is not JSON") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
            raise ValueError("webhook body has no event id")
        if not isinstance(payload.get("data"), dict):
            raise ValueError("webhook body has no data object")
        event = Event(payload["id"], _check_event_type(payload.get("type")), payload["data"])
        if event.id in self.seen_ids:
            raise ValueError(f"event {event.id!r} was already received")
        self.seen_ids.append(event.id)
        del self.seen_ids[:-MAX_SEEN_IDS]
        return event
