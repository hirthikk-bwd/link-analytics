import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from urllib.parse import urlsplit

import redis
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import metrics
from app.broker import ClickBroker, ClickEvent, RedisStreamBroker
from app.cache import LinkCache, make_redis
from app.config import settings
from app.db import SessionLocal, get_db, init_schema
from app.models import ClickHourly
from app.ratelimit import TokenBucket
from app.shortener import create_link, get_link
from app.urlcheck import InvalidUrl, validate_url
from app.worker import PurgeThread, WorkerThread


class CreateLink(BaseModel):
    url: str


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def referrer_host(header: str | None) -> str:
    if not header:
        return "direct"
    host = (urlsplit(header).hostname or "").lower()
    return host[:255] or "direct"


def parse_origins(raw: str) -> list[str]:
    """Split CORS_ORIGINS; tolerate spaces, quotes and trailing slashes (Origin has none)."""
    items = (o.strip().strip("\"'").rstrip("/") for o in raw.replace(";", ",").split(","))
    return [o for o in items if o]


def client_ip(request: Request) -> str:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()  # last hop is the one our proxy appended
    return request.client.host if request.client else "unknown"


def create_app(redis_client: redis.Redis | None = None, broker: ClickBroker | None = None):
    init_schema()
    client = redis_client if redis_client is not None else make_redis(settings.redis_url)
    if broker is None and client is not None:
        broker = RedisStreamBroker(client, settings.stream_name, settings.stream_group)
    cache = LinkCache(client, settings.cache_ttl_seconds)
    create_limiter = TokenBucket(client, "create", settings.create_rate_per_minute)
    redirect_limiter = TokenBucket(client, "redirect", settings.redirect_rate_per_minute)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        threads = []
        if settings.run_worker:
            threads.append(PurgeThread(SessionLocal))
            if broker is not None:
                threads.append(WorkerThread(broker, SessionLocal))
        for t in threads:
            t.start()
        yield
        for t in threads:
            t.stop()

    app = FastAPI(title="link-analytics", lifespan=lifespan)
    origins = parse_origins(settings.cors_origins)
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"]
    )

    def publish_click(code: str, referrer: str) -> None:
        if broker is None:
            return
        try:
            broker.publish(ClickEvent(code=code, ts=time.time(), referrer=referrer))
        except redis.RedisError:
            metrics.PUBLISH_ERRORS.inc()

    @app.get("/health")
    def health() -> dict:
        info: dict = {"status": "ok", "env": settings.app_env, "cache": client is not None}
        if client is not None:
            try:
                client.ping()
                client.xinfo_stream(settings.stream_name) if client.exists(
                    settings.stream_name
                ) else None
                info["redis"] = "ok"
            except redis.RedisError as exc:
                info["redis"] = type(exc).__name__  # class only: never echo the message
        return info

    @app.get("/metrics")
    def prometheus() -> Response:
        if broker is not None:
            try:
                lag, pending = broker.lag()
                metrics.CONSUMER_LAG.set(lag)
                metrics.CONSUMER_PENDING.set(pending)
            except redis.RedisError:
                pass
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/api/links", status_code=201)
    def create(body: CreateLink, request: Request, db: Session = Depends(get_db)) -> dict:
        if not create_limiter.allow(client_ip(request)):
            metrics.RATE_LIMITED.labels("create").inc()
            raise HTTPException(
                429, "Too many links created, slow down", headers={"Retry-After": "60"}
            )
        try:
            url = validate_url(body.url)
        except InvalidUrl as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        link = create_link(db, url, settings.link_ttl_hours)
        origin = settings.base_url.rstrip("/") or str(request.base_url).rstrip("/")
        return {
            "code": link.code,
            "short_url": f"{origin}/{link.code}",
            "url": link.url,
            "expires_at": _aware(link.expires_at).isoformat(),
        }

    @app.get("/api/links/{code}/stats")
    def stats(code: str, db: Session = Depends(get_db)) -> dict:
        link = get_link(db, code)
        if link is None:
            raise HTTPException(status_code=404, detail="Unknown link")
        hours = db.execute(
            select(ClickHourly.hour, func.sum(ClickHourly.clicks))
            .where(ClickHourly.code == code)
            .group_by(ClickHourly.hour)
            .order_by(ClickHourly.hour)
        ).all()
        refs = db.execute(
            select(ClickHourly.referrer, func.sum(ClickHourly.clicks))
            .where(ClickHourly.code == code)
            .group_by(ClickHourly.referrer)
            .order_by(func.sum(ClickHourly.clicks).desc())
        ).all()
        return {
            "code": code,
            "url": link.url,
            "expires_at": _aware(link.expires_at).isoformat(),
            "total_clicks": int(sum(n for _, n in hours)),
            "by_hour": [{"hour": _aware(h).isoformat(), "clicks": int(n)} for h, n in hours],
            "by_referrer": [{"referrer": r, "clicks": int(n)} for r, n in refs],
        }

    @app.get("/{code}")
    def redirect(
        code: str, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
    ) -> RedirectResponse:
        started = time.perf_counter()
        if not redirect_limiter.allow(client_ip(request)):
            metrics.RATE_LIMITED.labels("redirect").inc()
            raise HTTPException(429, "Too many requests", headers={"Retry-After": "10"})
        url = cache.get(code)
        if url is not None:
            metrics.REDIRECTS.labels("hit").inc()
        else:
            link = get_link(db, code)
            if link is None:
                metrics.REDIRECTS.labels("notfound").inc()
                raise HTTPException(status_code=404, detail="Unknown link")
            left = (_aware(link.expires_at) - datetime.now(UTC)).total_seconds()
            if left <= 0:
                metrics.REDIRECTS.labels("expired").inc()
                raise HTTPException(status_code=410, detail="Link expired")
            url = link.url
            cache.set(code, url, left)
            metrics.REDIRECTS.labels("miss").inc()
        background.add_task(publish_click, code, referrer_host(request.headers.get("referer")))
        metrics.REDIRECT_SECONDS.observe(time.perf_counter() - started)
        return RedirectResponse(url, status_code=302)

    return app


app = create_app()
