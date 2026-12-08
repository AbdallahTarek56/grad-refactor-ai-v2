import pytest

from subject import EventBus, collector, topic_matches, validate_topic


def test_validate_topic():
    assert validate_topic("a.b.c", allow_wildcards=False) == ["a", "b", "c"]
    assert validate_topic("a.*", allow_wildcards=True) == ["a", "*"]
    with pytest.raises(ValueError):
        validate_topic("a.*", allow_wildcards=False)
    with pytest.raises(ValueError):
        validate_topic("a..b", allow_wildcards=True)
    with pytest.raises(ValueError):
        validate_topic("", allow_wildcards=True)
    with pytest.raises(ValueError):
        validate_topic("a.b*", allow_wildcards=True)


def test_topic_matches():
    assert topic_matches("orders.paid", "orders.paid") is True
    assert topic_matches("orders.*", "orders.paid") is True
    assert topic_matches("orders.*", "orders") is False
    assert topic_matches("orders.*", "orders.a.b") is False
    assert topic_matches("*.paid", "invoices.paid") is True
    assert topic_matches("Orders.paid", "orders.paid") is False


def test_topic_matches_argument_order():
    assert topic_matches("a.*", "a.b") is True
    assert topic_matches("a.b", "a.*") is False


def test_subscribe_tokens_and_publish():
    bus = EventBus()
    handler, events = collector()
    assert bus.subscribe("user.created", handler) == 1
    assert bus.subscribe("user.*", handler) == 2
    assert bus.publish("user.created", {"id": 7}) == 2
    assert events == [("user.created", {"id": 7}), ("user.created", {"id": 7})]


def test_publish_no_match():
    bus = EventBus()
    handler, events = collector()
    bus.subscribe("a.b", handler)
    assert bus.publish("a.c") == 0
    assert events == []


def test_publish_rejects_wildcard_topic():
    with pytest.raises(ValueError):
        EventBus().publish("a.*")


def test_subscribe_rejects_bad_pattern():
    with pytest.raises(ValueError):
        EventBus().subscribe("a..b", lambda t, p: None)


def test_priority_then_subscription_order():
    bus = EventBus()
    order = []
    bus.subscribe("x", lambda t, p: order.append("low"), priority=-1)
    bus.subscribe("x", lambda t, p: order.append("first0"))
    bus.subscribe("x", lambda t, p: order.append("high"), priority=5)
    bus.subscribe("x", lambda t, p: order.append("second0"))
    bus.publish("x")
    assert order == ["high", "first0", "second0", "low"]


def test_unsubscribe():
    bus = EventBus()
    handler, events = collector()
    token = bus.subscribe("x", handler)
    assert bus.unsubscribe(token) is True
    assert bus.unsubscribe(token) is False
    assert bus.publish("x") == 0
    assert events == []


def test_once_subscription():
    bus = EventBus()
    handler, events = collector()
    bus.subscribe("x", handler, once=True)
    assert bus.publish("x", 1) == 1
    assert bus.publish("x", 2) == 0
    assert events == [("x", 1)]


def test_handler_errors_are_collected_and_delivery_continues():
    bus = EventBus()
    handler, events = collector()

    def boom(topic, payload):
        raise RuntimeError("bad")

    token = bus.subscribe("x", boom, priority=1)
    bus.subscribe("x", handler)
    assert bus.publish("x", "p") == 2
    assert events == [("x", "p")]
    assert len(bus.errors) == 1
    assert bus.errors[0][:2] == ("x", token)
    assert str(bus.errors[0][2]) == "bad"


def test_subscribe_during_publish_affects_only_later():
    bus = EventBus()
    handler, events = collector()

    def add_more(topic, payload):
        bus.subscribe("x", handler)

    bus.subscribe("x", add_more, once=True)
    assert bus.publish("x", 1) == 1
    assert events == []
    assert bus.publish("x", 2) == 1
    assert events == [("x", 2)]


def test_unsubscribe_during_publish_does_not_stop_current_delivery():
    bus = EventBus()
    handler, events = collector()
    tokens = {}

    def remover(topic, payload):
        bus.unsubscribe(tokens["h"])

    bus.subscribe("x", remover, priority=1)
    tokens["h"] = bus.subscribe("x", handler)
    assert bus.publish("x", 1) == 2
    assert bus.publish("x", 2) == 1
    assert events == [("x", 1)]


def test_calls_counter():
    bus = EventBus()
    bus.subscribe("a.*", lambda t, p: None)
    bus.publish("a.b")
    bus.publish("a.c")
    assert bus.matching("a.z")[0].calls == 2


def test_clear():
    bus = EventBus()
    bus.subscribe("a", lambda t, p: None)
    bus.subscribe("a", lambda t, p: None)
    bus.subscribe("b", lambda t, p: None)
    assert bus.clear("a") == 2
    assert bus.clear("a") == 0
    assert bus.clear() == 1
    assert bus.publish("b") == 0


def test_published_counts_and_busiest():
    bus = EventBus()
    for topic in ["b", "a", "b", "c", "a", "b", "d"]:
        bus.publish(topic)
    assert bus.published == {"b": 3, "a": 2, "c": 1, "d": 1}
    assert bus.busiest_topics() == [("b", 3), ("a", 2), ("c", 1)]
    assert bus.busiest_topics(1) == [("b", 3)]
    assert EventBus().busiest_topics() == []


def test_collector_with_existing_sink():
    sink = [("old", 0)]
    handler, events = collector(sink)
    handler("t", 1)
    assert events is sink
    assert sink == [("old", 0), ("t", 1)]


def test_buses_and_collectors_independent():
    first_handler, first_events = collector()
    _, second_events = collector()
    first_handler("t", 1)
    assert second_events == []
    bus_a, bus_b = EventBus(), EventBus()
    bus_a.subscribe("x", first_handler)
    assert bus_b.publish("x") == 0
    assert bus_b.subscribe("x", first_handler) == 1
