"""bus.py: the notification bus's listener, with a made-up Kafka. The tests
that use brick-observe's real events and subscriptions skip where it isn't
installed (deploy/install.sh puts it on brick1982)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from brick_panel import bus as bus_mod
from brick_panel.bus import Bus
from brick_panel.bus import Listener


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def event(**over):
    fields = {
        "kind": "cluster.node.down",
        "subject": "brick666",
        "severity": "warning",
        "state": "firing",
        "text": "brick666 is NotReady",
        "time": "2026-12-03T19:00:00Z",
    }
    return SimpleNamespace(**(fields | over))


class TestBus:
    def test_events_are_numbered_newest_last_and_kept_to_keep(self):
        b = Bus(keep=2)
        for subject in ("a", "b", "c"):
            b.heard(event(subject=subject), "alert")
        view = b.view()
        assert view["seq"] == 3
        assert [(e["seq"], e["subject"], e["sound"]) for e in view["events"]] == [(2, "b", "alert"), (3, "c", "alert")]
        assert view["events"][0]["text"] == "brick666 is NotReady"

    def test_live_only_while_kafka_answered_lately(self):
        clock = Clock()
        b = Bus(live_seconds=90, clock=clock)
        assert b.view()["live"] is False  # never answered
        b.answered()
        clock.now += 90
        assert b.view()["live"] is True
        clock.now += 1
        assert b.view()["live"] is False


class FakeNotify:
    """brick_observe.notify's part the listener uses."""

    class InvalidEvent(ValueError):
        pass

    class Event:
        @staticmethod
        def from_json(value):
            try:
                return SimpleNamespace(**json.loads(value))
            except (TypeError, ValueError) as e:
                raise FakeNotify.InvalidEvent(str(e)) from e

    @staticmethod
    def match(subs, e):
        return next((s for s in subs if s.kinds == e.kind), None)


class Message:
    def __init__(self, value: bytes | None = None, error: str | None = None) -> None:
        self._value, self._error = value, error

    def value(self):
        return self._value

    def error(self):
        return self._error


class FakeConsumer:
    """Answers with the topic's partitions, then hands out its messages, then
    stops the listener (so listen() returns)."""

    def __init__(self, listener_box: list, messages: list, partitions=(0,), topic_error=None) -> None:
        self.box, self.messages = listener_box, list(messages)
        self.partitions, self.topic_error = partitions, topic_error
        self.assigned, self.closed = None, False

    def list_topics(self, topic, timeout):
        meta = SimpleNamespace(partitions={p: None for p in self.partitions}, error=self.topic_error)
        return SimpleNamespace(topics={topic: meta})

    def assign(self, partitions):
        self.assigned = partitions

    def poll(self, timeout):
        if not self.messages:
            self.box[0].stop()
            return None
        return self.messages.pop(0)

    def close(self):
        self.closed = True


def fake_kafka(consumer: FakeConsumer):
    return SimpleNamespace(
        Consumer=lambda config: consumer,
        TopicPartition=lambda topic, partition, offset: (topic, partition, offset),
        OFFSET_END=-1,
    )


def listen(messages, subs, **consumer_args):
    box: list = []
    consumer = FakeConsumer(box, messages, **consumer_args)
    listener = Listener(
        Bus(), {"group.id": "brick-panel"}, subs, "notifications", kafka=fake_kafka(consumer), notify=FakeNotify
    )
    box.append(listener)
    listener.listen()
    return listener, consumer


def raw(**over) -> bytes:
    return json.dumps(vars(event(**over))).encode()


class TestListener:
    def test_reads_from_the_newest_event_and_keeps_the_picked_ones(self):
        subs = [
            SimpleNamespace(kinds="cluster.node.down", action="alert"),
            SimpleNamespace(kinds="host.disk.full", action="none"),
        ]
        messages = [
            Message(raw(subject="brick666")),
            Message(raw(kind="host.disk.full")),  # picked, but quiet
            Message(raw(kind="weather.rain")),  # no subscription
            Message(b"{not json"),  # not an event: logged, skipped
            Message(error="broker down"),
            Message(raw(subject="brick2000")),
        ]
        listener, consumer = listen(messages, subs)
        assert consumer.assigned == [("notifications", 0, -1)]
        assert consumer.closed
        view = listener.bus.view()
        assert [(e["subject"], e["sound"]) for e in view["events"]] == [("brick666", "alert"), ("brick2000", "alert")]
        assert view["live"] is True  # Kafka answered with the partitions

    def test_a_missing_topic_is_an_error_and_the_consumer_closes(self):
        box: list = []
        consumer = FakeConsumer(box, [], topic_error="UNKNOWN_TOPIC_OR_PART")
        listener = Listener(Bus(), {}, [], "notifications", kafka=fake_kafka(consumer), notify=FakeNotify)
        with pytest.raises(RuntimeError, match="no topic notifications"):
            listener.listen()
        assert consumer.closed
        assert listener.bus.view()["live"] is False


class TestFromSettings:
    def test_off_without_a_password(self, settings):
        assert bus_mod.from_settings(settings, metrics=None, environ={}) is None

    def test_off_without_the_libraries(self, settings, monkeypatch):
        import builtins

        real_import = builtins.__import__

        def no_kafka(name, *args, **kwargs):
            if name == "confluent_kafka":
                raise ImportError("No module named 'confluent_kafka'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", no_kafka)
        assert bus_mod.from_settings(settings, metrics=None, environ={bus_mod.PASSWORD_ENV: "pw"}) is None


@pytest.fixture
def notify():
    return pytest.importorskip("brick_observe.notify", reason="brick-observe isn't installed (deploy/install.sh)")


class TestWithBrickObserve:
    def test_the_default_subscriptions_sound_every_firing_event(self, settings, notify):
        subs = bus_mod.subscriptions(notify, settings["bus"]["subscriptions"])
        firing = notify.Event(
            source="alertmanager",
            kind="cluster.alert.target-down",
            severity="info",
            subject="brick9000",
            text="brick9000 is down",
        )
        assert notify.match(subs, firing).action == "alert"
        assert notify.match(subs, firing.resolved()) is None

    def test_an_action_that_isnt_a_sound_is_refused(self, notify):
        with pytest.raises(ValueError, match="not a sound"):
            bus_mod.subscriptions(notify, [{"kinds": ["*"], "action": "siren"}])

    def test_bad_subscriptions_turn_the_bus_off(self, settings, notify):
        pytest.importorskip("confluent_kafka")
        settings["bus"]["subscriptions"] = [{"kinds": ["*"], "action": "siren"}]
        assert bus_mod.from_settings(settings, metrics=None, environ={bus_mod.PASSWORD_ENV: "pw"}) is None

    def test_a_real_event_on_the_wire_is_heard(self, notify):
        subs = bus_mod.subscriptions(notify, [{"kinds": ["cluster.*"], "min_severity": "warning", "action": "alert"}])
        sent = notify.Event(
            source="brick-status",
            kind="cluster.node.down",
            severity="warning",
            subject="brick666",
            text="brick666 is NotReady",
        )
        listener = Listener(Bus(), {}, subs, "notifications", kafka=None, notify=notify)
        listener.take(sent.to_json())  # bytes, as Kafka hands them over
        listener.take(sent.resolved().to_json())  # no states in the rule: resolved sounds too
        assert [e["state"] for e in listener.bus.view()["events"]] == ["firing", "resolved"]
