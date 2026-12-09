# Deploying the free-tier demo

Shape: static site on Cloudflare Pages, API (+ in-process worker) on Render free, Postgres on Neon,
Redis on Redis Cloud free. Verify each provider's current free-plan limits before relying on them.

1. **Postgres (Neon).** Create a project, copy the connection string (`postgresql://...?sslmode=require`).
2. **Redis (Redis Cloud free).** Create a database, copy the `redis://default:<password>@host:port` URL.
   First check that Streams commands work: `XADD`, `XGROUP CREATE`, `XREADGROUP`, `XAUTOCLAIM`.
3. **API (Render).** New Blueprint from this repo (uses `render.yaml`). Set `DATABASE_URL`,
   `REDIS_URL`, `BASE_URL` (the Render URL) and `CORS_ORIGINS` (the Pages URL). The worker and
   the expired-link purge run inside the API process (`RUN_WORKER=true`) because Render's free tier
   has no background workers.
4. **Site (Cloudflare Pages).** Connect this repo, build command empty, output directory `site`.
   Edit `site/config.js` so `API_BASE` is the Render URL.
5. **Keep it awake (optional).** Point a free uptime pinger at `https://<api>/health`. The site also
   has a "waking up" status for cold starts.

Secrets go in the providers' dashboards only. Never commit connection strings.
