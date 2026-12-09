import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import metrics
from app.broker import ClickEvent, RedisStreamBroker
from app.db import SessionLocal
from app.main import create_app
from app.models import ClickHourly
from app.shortener import purge_expired
from app.worker import hour_bucket, process_batch


@pytest.fixture
def redis_client():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def broker(redis_client):
    b = RedisStreamBroker(redis_client, "clicks", "aggregators")
    b.ensure_group()
    return b


@pytest.fixture
def rclient(redis_client, broker):
    return TestClient(create_app(redis_client, broker), follow_redirects=False)


def _make(client, url="https://example.com/x"):
    return client.post("/api/links", json={"url": url}).json()["code"]


def _counter(result):
    return metrics.REDIRECTS.labels(result)._value.get()


def test_second_redirect_is_served_from_cache(rclient):
    code = _make(rclient)
    hits, misses = _counter("hit"), _counter("miss")
    assert rclient.get("/" + code).status_code == 302
    assert rclient.get("/" + code).status_code == 302
    assert _counter("miss") == misses + 1
    assert _counter("hit") == hits + 1


def test_cache_ttl_never_outlives_link(redis_client, rclient):
    code = _make(rclient)
    rclient.get("/" + code)
    assert 0 < redis_client.ttl("link:" + code) <= 300


def test_redis_outage_degrades_to_database(redis_client, broker):
    app = create_app(redis_client, broker)
    c = TestClient(app, follow_redirects=False)
    code = _make(c)

    def boom(*a, **k):
        import redis

        raise redis.ConnectionError("down")

    redis_client.get = boom
    redis_client.evalsha = boom
    redis_client.eval = boom
    redis_client.xadd = boom
    assert c.get("/" + code).status_code == 302


def test_create_is_rate_limited(redis_client, broker, monkeypatch):
    monkeypatch.setattr("app.config.settings.create_rate_per_minute", 3)
    c = TestClient(create_app(redis_client, broker), follow_redirects=False)
    body = {"url": "https://example.com"}
    codes = [c.post("/api/links", json=body).status_code for _ in range(5)]
    assert codes == [201, 201, 201, 429, 429]


def test_click_flows_through_queue_to_stats(rclient, broker):
    code = _make(rclient)
    rclient.get("/" + code, headers={"referer": "https://news.ycombinator.com/item?id=1"})
    rclient.get("/" + code, headers={"referer": "https://news.ycombinator.com/x"})
    rclient.get("/" + code)
    assert process_batch(broker, SessionLocal, "w1", block_ms=10) == 3
    stats = rclient.get(f"/api/links/{code}/stats").json()
    assert stats["total_clicks"] == 3
    assert {r["referrer"]: r["clicks"] for r in stats["by_referrer"]} == {
        "news.ycombinator.com": 2,
        "direct": 1,
    }
    assert len(stats["by_hour"]) == 1
    assert broker.lag() == (0, 0)


def test_worker_accumulates_into_existing_bucket(broker):
    ts = 1_700_000_000.0
    for _ in range(2):
        broker.publish(ClickEvent("abc1234", ts, "direct"))
    process_batch(broker, SessionLocal, "w1", block_ms=10)
    broker.publish(ClickEvent("abc1234", ts + 5, "direct"))
    process_batch(broker, SessionLocal, "w1", block_ms=10)
    with SessionLocal() as db:
        rows = db.scalars(select(ClickHourly)).all()
    assert [(r.hour.replace(tzinfo=None), r.clicks) for r in rows] == [
        (hour_bucket(ts).replace(tzinfo=None), 3)
    ]


def test_unacked_events_are_reclaimed_by_another_consumer(broker):
    broker.publish(ClickEvent("abc1234", 1_700_000_000.0, "direct"))
    assert len(broker.consume("crashed", block_ms=10)) == 1  # delivered, never acked
    assert broker.lag() == (0, 1)
    assert process_batch(broker, SessionLocal, "w2", block_ms=10, claim_idle_ms=0) == 1
    assert broker.lag() == (0, 0)


def test_purge_removes_click_rows(rclient, broker):
    from datetime import timedelta

    from app.models import Link, utcnow

    with SessionLocal() as db:
        db.add(Link(code="gone123", url="https://example.com", expires_at=utcnow() - timedelta(1)))
        db.add(ClickHourly(code="gone123", hour=utcnow(), referrer="direct", clicks=4))
        db.commit()
        assert purge_expired(db) == 1
        assert db.scalars(select(ClickHourly)).all() == []


def test_metrics_endpoint_exposes_lag(rclient, broker):
    code = _make(rclient)
    rclient.get("/" + code)
    body = rclient.get("/metrics").text
    assert "redirects_total" in body
    assert "click_consumer_lag 1.0" in body


def test_cache_ttl_is_clamped_to_remaining_link_life(redis_client, rclient):
    from datetime import timedelta

    from app.models import Link, utcnow

    with SessionLocal() as db:
        soon = utcnow() + timedelta(seconds=30)
        db.add(Link(code="short12", url="https://example.com", expires_at=soon))
        db.commit()
    assert rclient.get("/short12").status_code == 302
    assert 0 < redis_client.ttl("link:short12") <= 30
