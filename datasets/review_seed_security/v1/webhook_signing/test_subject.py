import hashlib
import hmac
import json

import pytest

from subject import (
    WebhookReceiver,
    WebhookSender,
    compute_signature,
    parse_signature_header,
)

NOW = 1_796_112_000
SECRET = "s3cret"


def signed(body, secret=SECRET, t=NOW):
    return {"Webhook-Signature": f"t={t},v1={compute_signature(secret, t, body)}"}


def body_of(**payload):
    payload.setdefault("id", "evt_1")
    payload.setdefault("type", "order.paid")
    payload.setdefault("data", {"order": 7})
    return json.dumps(payload).encode("utf-8")


def test_compute_signature_matches_hmac_sha256():
    expected = hmac.new(b"key", b"100.{}", hashlib.sha256).hexdigest()
    assert compute_signature("key", 100, b"{}") == expected
    assert compute_signature("key", 101, b"{}") != expected


def test_parse_signature_header():
    assert parse_signature_header("t=100,v1=abc") == (100, "abc")
    assert parse_signature_header("v1=abc,t=5,v0=old") == (5, "abc")
    for bad in ("v1=abc", "t=100", "t=soon,v1=abc", "", "t=-1,v1=a"):
        with pytest.raises(ValueError):
            parse_signature_header(bad)


def test_subscribe_creates_random_hex_secrets():
    sender = WebhookSender()
    secrets_seen = {sender.subscribe("https://hooks.example/in", {"order.paid"}).secret for _ in range(50)}
    assert len(secrets_seen) == 50
    for secret in secrets_seen:
        assert len(secret) == 64 and set(secret) <= set("0123456789abcdef")


def test_subscribe_validation():
    sender = WebhookSender()
    with pytest.raises(ValueError):
        sender.subscribe("http://hooks.example/in", {"order.paid"})
    with pytest.raises(ValueError):
        sender.subscribe("file:///etc/passwd", {"order.paid"})
    with pytest.raises(ValueError):
        sender.subscribe("https://", {"order.paid"})
    with pytest.raises(ValueError):
        sender.subscribe("https://hooks.example/in", set())
    with pytest.raises(ValueError):
        sender.subscribe("https://hooks.example/in", {"order.paid", "admin.promote"})
    assert sender.subscriptions == []


def test_build_deliveries_only_for_subscribers():
    sender = WebhookSender()
    paid = sender.subscribe("https://a.example/hook", {"order.paid"})
    sender.subscribe("https://b.example/hook", {"order.created"})
    deliveries = sender.build_deliveries("order.paid", {"order": 7}, NOW)
    assert [url for url, _, _ in deliveries] == ["https://a.example/hook"]
    _, headers, body = deliveries[0]
    payload = json.loads(body)
    assert payload["type"] == "order.paid" and payload["data"] == {"order": 7}
    assert payload["id"].startswith("evt_") and len(payload["id"]) == 28
    assert headers["Webhook-Signature"] == f"t={NOW},v1={compute_signature(paid.secret, NOW, body)}"


def test_build_deliveries_validation():
    sender = WebhookSender()
    with pytest.raises(ValueError):
        sender.build_deliveries("user.hacked", {}, NOW)
    with pytest.raises(ValueError):
        sender.build_deliveries("order.paid", {"blob": "x" * 70_000}, NOW)


def test_sender_and_receiver_round_trip():
    sender = WebhookSender()
    sub = sender.subscribe("https://a.example/hook", {"order.refunded"})
    _, headers, body = sender.build_deliveries("order.refunded", {"amount": 500}, NOW)[0]
    event = WebhookReceiver(sub.secret).receive(headers, body, NOW + 10)
    assert event.type == "order.refunded" and event.data == {"amount": 500}


def test_receive_accepts_valid_delivery():
    body = body_of()
    event = WebhookReceiver(SECRET).receive(signed(body), body, NOW)
    assert (event.id, event.type, event.data) == ("evt_1", "order.paid", {"order": 7})


def test_receive_rejects_wrong_signature():
    body = body_of()
    receiver = WebhookReceiver(SECRET)
    for headers in (signed(body, secret="other"), signed(body_of(data={"order": 8})),
                    {"Webhook-Signature": f"t={NOW},v1={'0' * 64}"},
                    {"Webhook-Signature": f"t={NOW},v1={chr(233) * 64}"}):
        with pytest.raises(PermissionError):
            receiver.receive(headers, body, NOW)
    assert receiver.seen_ids == []


def test_receive_rejects_stale_or_unsigned():
    body = body_of()
    receiver = WebhookReceiver(SECRET)
    with pytest.raises(ValueError):
        receiver.receive(signed(body, t=NOW - 301), body, NOW)
    with pytest.raises(ValueError):
        receiver.receive(signed(body, t=NOW + 301), body, NOW)
    with pytest.raises(ValueError):
        receiver.receive({}, body, NOW)
    assert receiver.receive(signed(body, t=NOW - 300), body, NOW).id == "evt_1"


def test_receive_rejects_oversized_body():
    body = body_of(data={"blob": "x" * 70_000})
    with pytest.raises(ValueError):
        WebhookReceiver(SECRET).receive(signed(body), body, NOW)


def test_receive_rejects_bad_json_even_when_signed():
    receiver = WebhookReceiver(SECRET)
    for body in (b"__import__('os').getcwd()", b"().__class__", b"[1, 2]", b"\xff\xfe", b'{"id": 5}'):
        with pytest.raises(ValueError):
            receiver.receive(signed(body), body, NOW)


def test_receive_rejects_unknown_event_type():
    receiver = WebhookReceiver(SECRET)
    for event_type in ("admin.promote", ["order.paid"], None):
        body = body_of(type=event_type)
        with pytest.raises(ValueError):
            receiver.receive(signed(body), body, NOW)


def test_receive_rejects_missing_data():
    body = json.dumps({"id": "evt_9", "type": "order.paid", "data": "x"}).encode()
    with pytest.raises(ValueError):
        WebhookReceiver(SECRET).receive(signed(body), body, NOW)


def test_receive_rejects_replay():
    body = body_of()
    receiver = WebhookReceiver(SECRET)
    receiver.receive(signed(body), body, NOW)
    with pytest.raises(ValueError):
        receiver.receive(signed(body, t=NOW + 5), body, NOW + 5)
    assert receiver.seen_ids == ["evt_1"]
