"""The notification bus (brick-k8s-config#46, step 5): Kafka's `notifications`
topic, where brick9000's board, Alertmanager and anything else put events
(brick-observe's brick_observe.notify has their schema). The panel reads it
from the newest event on and sounds the events its subscriptions pick
(settings `bus`), as soon as they're on the bus: Prometheus' alerts no longer
wait for the panel's next poll of Prometheus.

The page gets the picked events, numbered, in /api/state's `bus`, and sounds
each new one once. While the bus is live, Prometheus' alerts sound from it
only (the ALERTS screen still reads Prometheus); overwatch's and the
weather's sound as before. When Kafka stops answering, the page goes back to
sounding Prometheus' alerts from the poll.

Off (the panel as before) without BRICK_PANEL_KAFKA_PASSWORD in
~/.config/brick-panel/env (deploy/kafka-credentials puts it there with the
cluster CA), without brick-observe and python3-confluent-kafka
(deploy/install.sh), or with subscriptions it can't read (logged).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .metrics import Metrics
from .sound import EVENTS

log = logging.getLogger(__name__)

PASSWORD_ENV = "BRICK_PANEL_KAFKA_PASSWORD"
QUIET = "none"  # a subscription's action that picks an event and sounds nothing


class Bus:
    """The events the panel's subscriptions picked, newest last, each with a
    number the page sounds it by once; and whether Kafka is answering."""

    def __init__(self, keep: int = 20, live_seconds: float = 90, clock: Callable[[], float] = time.time) -> None:
        self.live_seconds, self.clock = live_seconds, clock
        self._events: deque[dict] = deque(maxlen=keep)
        self._seq = 0
        self._answered: float | None = None  # clock() of Kafka's last answer
        self._lock = threading.Lock()

    def heard(self, event: Any, sound: str) -> None:
        """A picked event (a brick_observe.notify.Event) and the sound it gets."""
        with self._lock:
            self._seq += 1
            self._events.append(
                {
                    "seq": self._seq,
                    "sound": sound,
                    "kind": event.kind,
                    "subject": event.subject,
                    "severity": event.severity,
                    "state": event.state,
                    "text": event.text,
                    "time": event.time,
                }
            )

    def answered(self) -> None:
        with self._lock:
            self._answered = self.clock()

    def view(self) -> dict:
        with self._lock:
            live = self._answered is not None and self.clock() - self._answered <= self.live_seconds
            return {"live": live, "seq": self._seq, "events": list(self._events)}


class Listener(threading.Thread):
    """Reads the topic from its newest event on, forever: the partitions
    assigned (no group to join, nothing committed, so nothing missed while
    the panel was off is replayed), and Kafka's answer checked every
    `check_seconds`. Any failure starts it over after `retry_seconds`."""

    def __init__(
        self,
        bus: Bus,
        config: Mapping[str, str],
        subs: list,
        topic: str,
        *,
        kafka: Any,
        notify: Any,
        metrics: Metrics | None = None,
        check_seconds: float = 30,
        retry_seconds: float = 10,
    ) -> None:
        super().__init__(name="bus", daemon=True)
        self.bus, self.config, self.subs, self.topic = bus, dict(config), subs, topic
        self.kafka, self.notify, self.metrics = kafka, notify, metrics
        self.check_seconds, self.retry_seconds = check_seconds, retry_seconds
        self._stopping = threading.Event()
        self._up(False)

    def run(self) -> None:
        while not self._stopping.is_set():
            try:
                self.listen()
            except Exception as e:  # noqa: BLE001 - logged, tried again: the panel carries on
                log.warning("bus: %s; again in %.0f s", e, self.retry_seconds)
                self._up(False)
                self._stopping.wait(self.retry_seconds)

    def stop(self) -> None:
        self._stopping.set()

    def listen(self) -> None:
        k = self.kafka
        consumer = k.Consumer(self.config)
        try:
            consumer.assign([k.TopicPartition(self.topic, p, k.OFFSET_END) for p in self._partitions(consumer)])
            log.info("bus: listening to %s", self.topic)
            checked = time.monotonic()
            while not self._stopping.is_set():
                if time.monotonic() - checked >= self.check_seconds:
                    checked = time.monotonic()
                    self._check(consumer)
                message = consumer.poll(1.0)
                if message is None:
                    continue
                if message.error():
                    log.debug("bus: %s", message.error())
                    continue
                self.take(message.value())
        finally:
            consumer.close()

    def _partitions(self, consumer: Any) -> list[int]:
        """The topic's partitions; that Kafka answered is news for the page."""
        topic = consumer.list_topics(self.topic, timeout=10).topics.get(self.topic)
        if topic is None or topic.error is not None or not topic.partitions:
            raise RuntimeError(f"no topic {self.topic}: {getattr(topic, 'error', None)}")
        self.bus.answered()
        self._up(True)
        return sorted(topic.partitions)

    def _check(self, consumer: Any) -> None:
        """Is Kafka still answering? librdkafka reconnects by itself, so a
        failure here only tells the page (live goes false within live_seconds)."""
        try:
            self._partitions(consumer)
        except Exception as e:  # noqa: BLE001 - KafkaException and a missing topic alike
            log.warning("bus: Kafka not answering: %s", e)
            self._up(False)

    def take(self, value: bytes | None) -> None:
        """One message: the bus keeps it if it's an event a subscription picks."""
        try:
            event = self.notify.Event.from_json(value)
        except self.notify.InvalidEvent as e:
            log.warning("bus: not a notification event: %s", e)
            return
        sub = self.notify.match(self.subs, event)
        if sub is None or sub.action == QUIET:
            return
        self.bus.heard(event, sub.action)
        if self.metrics:
            self.metrics.inc("panel_bus_events_total", sound=sub.action)

    def _up(self, up: bool) -> None:
        if self.metrics:
            self.metrics.set("panel_feed_up", 1 if up else 0, feed="bus")


def subscriptions(notify: Any, rules: list) -> list:
    """The settings' subscriptions; each action a sound of the page's, or "none"."""
    subs = notify.subscriptions(rules)
    for i, sub in enumerate(subs):
        if sub.action not in (*EVENTS, QUIET):
            raise ValueError(
                f"subscription {i}: action {sub.action!r} is not a sound ({', '.join(EVENTS)}) or {QUIET!r}"
            )
    return subs


def from_settings(settings: dict, metrics: Metrics | None, environ: Mapping[str, str] = os.environ) -> Listener | None:
    """The bus's listener, not started; None (and why, logged) when it's off."""
    s = settings["bus"]
    password = environ.get(PASSWORD_ENV, "")
    if not password:
        log.info("bus off: no %s", PASSWORD_ENV)
        return None
    try:
        import confluent_kafka
        from brick_observe import notify
    except ImportError as e:
        log.warning("bus off: %s (deploy/install.sh)", e)
        return None
    try:
        subs = subscriptions(notify, s["subscriptions"])
    except ValueError as e:
        log.error("bus off: settings bus.subscriptions: %s", e)
        return None
    config = notify.kafka_config(
        s["bootstrap"], user=s["user"], password=password, ca_file=str(Path(s["ca_file"]).expanduser())
    ) | {"group.id": s["group"], "enable.auto.commit": "false"}
    return Listener(Bus(s["keep"]), config, subs, s["topic"], kafka=confluent_kafka, notify=notify, metrics=metrics)
