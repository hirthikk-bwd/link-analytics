import logging
import threading
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import metrics
from app.broker import ClickBroker, ClickEvent
from app.models import ClickHourly

log = logging.getLogger("worker")


def hour_bucket(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, UTC).replace(minute=0, second=0, microsecond=0)


def aggregate(events: list[ClickEvent]) -> Counter:
    counts: Counter = Counter()
    for e in events:
        counts[(e.code, hour_bucket(e.ts), e.referrer)] += 1
    return counts


def _write(session_factory: sessionmaker, counts: Counter) -> None:
    with session_factory() as db:
        for (code, hour, referrer), n in counts.items():
            row = db.scalar(
                select(ClickHourly).where(
                    ClickHourly.code == code,
                    ClickHourly.hour == hour,
                    ClickHourly.referrer == referrer,
                )
            )
            if row is None:
                db.add(ClickHourly(code=code, hour=hour, referrer=referrer, clicks=n))
            else:
                row.clicks += n
        db.commit()


def process_batch(
    broker: ClickBroker,
    session_factory: sessionmaker,
    consumer: str,
    count: int = 100,
    block_ms: int = 1000,
    claim_idle_ms: int = 30_000,
) -> int:
    """Read a batch, add it to the hourly table, then ack. Returns events processed.

    Commit happens before ack, so a crash in between redelivers the batch: at-least-once.
    """
    messages = broker.claim_stale(consumer, claim_idle_ms, count)
    messages += broker.consume(consumer, count, block_ms)
    if not messages:
        return 0
    counts = aggregate([event for _, event in messages])
    try:
        _write(session_factory, counts)
    except IntegrityError:
        _write(session_factory, counts)  # lost an insert race on the unique bucket; retry once
    broker.ack([mid for mid, _ in messages])
    metrics.CLICKS_PROCESSED.inc(len(messages))
    return len(messages)


class WorkerThread(threading.Thread):
    def __init__(self, broker: ClickBroker, session_factory: sessionmaker, consumer: str = "w1"):
        super().__init__(daemon=True, name="click-worker")
        self.broker = broker
        self.session_factory = session_factory
        self.consumer = consumer
        self._stop_event = threading.Event()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.broker.ensure_group()
                process_batch(self.broker, self.session_factory, self.consumer, block_ms=2000)
            except Exception:  # keep the loop alive across Redis/DB blips
                log.exception("worker batch failed")
                self._stop_event.wait(2.0)

    def stop(self) -> None:
        self._stop_event.set()


class PurgeThread(threading.Thread):
    """Deletes expired links (and their click rows) so the free database does not grow forever."""

    def __init__(self, session_factory: sessionmaker, interval_s: float = 600.0):
        super().__init__(daemon=True, name="link-purge")
        self.session_factory = session_factory
        self.interval_s = interval_s
        self._stop_event = threading.Event()

    def run(self) -> None:
        from app.shortener import purge_expired

        while not self._stop_event.is_set():
            try:
                with self.session_factory() as db:
                    purge_expired(db)
            except Exception:
                log.exception("purge failed")
            self._stop_event.wait(self.interval_s)

    def stop(self) -> None:
        self._stop_event.set()
