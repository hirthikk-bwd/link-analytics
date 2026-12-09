# Load tests

k6 runs inside Docker, against the local compose stack. **Never run it against the free hosted demo.**

```bash
export REDIRECT_RATE_PER_MINUTE=100000000 CREATE_RATE_PER_MINUTE=1000   # lift the limiter for tests
docker compose --profile obs --profile nocache up -d --build
docker compose --profile load run --rm -T k6 run \
  -e TARGET=http://app:8000 -e RATE=300 -e DURATION=20s \
  --summary-export=/scripts/results/cached-300.json redirect.js
# baseline with Redis switched off (same code, same database):
docker compose --profile load run --rm -T k6 run \
  -e TARGET=http://app_nocache:8000 -e RATE=300 -e DURATION=20s \
  --summary-export=/scripts/results/nocache-300.json redirect.js
```

`app` has the Redis cache on, `app_nocache` has Redis off (every redirect hits PostgreSQL).
Restart `app_nocache` between runs if a run overloaded it.

## Results (2026-12-09)

One run per cell, 20 s each, constant arrival rate, `GET /{code}` with redirects not followed.
Machine: a Windows laptop running Docker Desktop, one uvicorn process per API, PostgreSQL 16 and
Redis 7 in containers on the same host. Treat these as indicative, not benchmark-grade.

| Target rate | Variant | Achieved req/s | median | p95 | p99 | errors |
|---|---|---|---|---|---|---|
| 300/s | cache on | 268 | 3.0 ms | 17.0 ms | 35.3 ms | 0% |
| 300/s | cache off | 270 | 1.9 ms | 28.9 ms | 53.8 ms | 0% |
| 500/s | cache on | 378 | 905 ms | 1132 ms | 2671 ms | 0% (1398 arrivals dropped) |
| 500/s | cache off | 3 | n/a | 32 s | 32 s | 17% (timeouts) |
| 800/s | cache on | 437 | 877 ms | 1045 ms | 2070 ms | 0% (6937 arrivals dropped) |
| 800/s | cache off | 3 | n/a | 32 s | 32 s | 18% (timeouts) |

What these show, and what they do not:

- **Below saturation the cache does not make redirects faster here.** At 300 req/s the median is
  slightly *worse* with the cache (3.0 vs 1.9 ms) because each cached request still pays for the
  rate limiter and cache round-trips to Redis, while a PostgreSQL primary-key lookup on localhost is
  about a millisecond. p95/p99 were better with the cache. Do not quote a "Nx faster" figure from
  this data.
- **The cache's value is protecting the database.** With the cache off, the API holds 15 database
  connections (SQLAlchemy default pool); at 500 req/s requests queue behind them, hit the 30 s pool
  timeout, and throughput collapses (65 `QueuePool limit` errors in the logs). With the cache on,
  most requests never touch the pool, and the API degrades gracefully, serving roughly 380 to 440
  req/s with 0% errors but high latency, because a single uvicorn process is the ceiling.
- The next step for throughput would be several uvicorn workers; not done.
- The hosted free tier (Render + Redis Cloud, 100 ops/s cap) will be far lower than these numbers:
  each redirect costs about 3 Redis commands (limiter, cache read, queue write).
