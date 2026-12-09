from prometheus_client import Counter, Gauge, Histogram

REDIRECTS = Counter("redirects_total", "Redirect requests", ["result"])  # hit|miss|notfound|expired
REDIRECT_SECONDS = Histogram(
    "redirect_duration_seconds",
    "Time spent serving a redirect",
    buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
)
RATE_LIMITED = Counter("rate_limited_total", "Requests rejected by the limiter", ["route"])
PUBLISH_ERRORS = Counter("click_publish_errors_total", "Click events that failed to queue")
CLICKS_PROCESSED = Counter("clicks_processed_total", "Click events aggregated by the worker")
CONSUMER_LAG = Gauge("click_consumer_lag", "Click events not yet delivered to the worker")
CONSUMER_PENDING = Gauge("click_consumer_pending", "Click events delivered but not yet acked")
