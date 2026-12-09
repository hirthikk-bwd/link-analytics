"""Click-event broker. The app depends on the ClickBroker protocol, not on Redis directly."""
from dataclasses import dataclass
from typing import Protocol

import redis


@dataclass(frozen=True)
class ClickEvent:
    code: str
    ts: float  # unix seconds
    referrer: str


class ClickBroker(Protocol):
    def publish(self, event: ClickEvent) -> None: ...
    def ensure_group(self) -> None: ...
    def consume(
        self, consumer: str, count: int = 100, block_ms: int = 1000
    ) -> list[tuple[str, ClickEvent]]: ...
    def claim_stale(
        self, consumer: str, min_idle_ms: int = 30_000, count: int = 100
    ) -> list[tuple[str, ClickEvent]]: ...
    def ack(self, ids: list[str]) -> None: ...
    def lag(self) -> tuple[int, int]: ...  # (undelivered, pending)


def _decode(fields: dict) -> ClickEvent:
    return ClickEvent(code=fields["code"], ts=float(fields["ts"]), referrer=fields["referrer"])


class RedisStreamBroker:
    """Redis Streams with a consumer group: at-least-once delivery, acks, stale-claim, lag."""

    def __init__(self, client: redis.Redis, stream: str, group: str, maxlen: int = 50_000):
        self.client = client
        self.stream = stream
        self.group = group
        self.maxlen = maxlen

    def publish(self, event: ClickEvent) -> None:
        self.client.xadd(
            self.stream,
            {"code": event.code, "ts": repr(event.ts), "referrer": event.referrer},
            maxlen=self.maxlen,
            approximate=True,
        )

    def ensure_group(self) -> None:
        try:
            self.client.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def consume(self, consumer: str, count: int = 100, block_ms: int = 1000):
        rows = self.client.xreadgroup(
            self.group, consumer, {self.stream: ">"}, count=count, block=block_ms
        )
        return [(mid, _decode(f)) for _, entries in rows or [] for mid, f in entries]

    def claim_stale(self, consumer: str, min_idle_ms: int = 30_000, count: int = 100):
        """Take over events another consumer received but never acked (e.g. it crashed)."""
        result = self.client.xautoclaim(
            self.stream,
            self.group,
            consumer,
            min_idle_time=min_idle_ms,
            start_id="0-0",
            count=count,
        )
        entries = result[1]
        return [(mid, _decode(f)) for mid, f in entries if f]

    def ack(self, ids: list[str]) -> None:
        if ids:
            self.client.xack(self.stream, self.group, *ids)

    def lag(self) -> tuple[int, int]:
        for info in self.client.xinfo_groups(self.stream):
            if info["name"] == self.group:
                return int(info.get("lag") or 0), int(info["pending"])
        return 0, 0
