# Link Analytics

**Live demo:** https://link-analytics.hirthik-webdev.workers.dev (site) | API: https://link-analytics-api-q0qs.onrender.com/health
Hosted on free tiers (Cloudflare, Render, Neon, Redis Cloud): the first request after idle can take up to a minute.

A URL shortener with live click analytics, built to show backend engineering: caching, rate
limiting, an event queue with a worker, aggregation in PostgreSQL, metrics, and load testing.

```
click -> FastAPI -> token bucket (Redis) -> cache (Redis) -> 302 redirect
                                              | miss
                                          PostgreSQL
FastAPI -> XADD click event -> Redis Stream -> worker -> PostgreSQL hourly totals -> stats API
```

- **Redirect path:** cache-aside lookup (hit never touches the DB, TTL never outlives the link),
  a token-bucket limiter in one atomic Lua call, 302 redirects (so every click is counted).
  The click event is published after the response is sent. Redis failures degrade to PostgreSQL and
  never break redirects (limiter fails open).
- **Queue:** Redis Streams consumer group behind a small `ClickBroker` protocol
  (`app/broker.py`). At-least-once delivery: the worker commits to PostgreSQL, then acks. Events
  left unacked by a crashed consumer are claimed by another. A Kafka/Redpanda adapter is not built.
- **Aggregation:** clicks by link, hour and referrer host in `click_hourly`, read by
  `GET /api/links/{code}/stats`.
- **Demo safety:** public creation, links expire after 24 h and are purged; http/https only, no
  credentials, no private or local addresses; creation rate-limited per IP.
- **Observability:** `/metrics` (Prometheus): redirects by result, latency histogram, rate-limited
  count, consumer lag/pending, publish errors. Grafana dashboard is provisioned in
  `observability/`.

## Run locally

```bash
docker compose up -d --build          # API :8000, worker, Postgres, Redis
python -m http.server 5173 --directory site   # the website at http://localhost:5173
docker compose --profile obs up -d    # + Prometheus :9090, Grafana :3000
```

Without Docker: `pip install -e ".[dev]"`, `cp .env.example .env`, `uvicorn app.main:app`
(no Redis means no cache, limiter or click queue).

## API

| Method | Path | |
|---|---|---|
| POST | `/api/links` `{"url": "..."}` | create (201), 422 invalid URL, 429 rate limited |
| GET | `/{code}` | 302 redirect, 404 unknown, 410 expired |
| GET | `/api/links/{code}/stats` | total, by hour, by referrer |
| GET | `/health`, `/metrics` | |

## Tests

```bash
pytest && ruff check .
```

34 tests use in-memory SQLite and fakeredis (including its Lua and Streams support). The compose
stack was also exercised end to end on real PostgreSQL and Redis, which caught a startup race
between two containers creating the schema (fixed with an advisory lock).

## Load test results

See `loadtest/README.md`. Short version, measured locally: with the cache the API stays up to
~380-440 req/s; without it, it collapses between 300 and 500 req/s because the 15-connection DB pool
saturates. Below saturation the cache does **not** reduce median latency on localhost.

## Known limits

- One uvicorn process; at-least-once (not exactly-once) click counting.
- Rate limits key on client IP; behind a proxy set `TRUST_PROXY=true`.
- Free-tier Redis caps (about 100 ops/s) bound the hosted demo's throughput. Redis Cloud free has no persistence, so queued clicks not yet processed could be lost on a Redis restart (links and hourly totals live in Postgres).
- Deployment steps: `docs/deploy.md`.
