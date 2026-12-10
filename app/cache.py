import redis


def make_redis(url: str) -> redis.Redis | None:
    if not url:
        return None
    if not url.startswith(("redis://", "rediss://", "unix://")):
        raise ValueError("REDIS_URL must start with redis:// or rediss:// (value not shown)")
    return redis.Redis.from_url(
        url, decode_responses=True, socket_timeout=1.0, socket_connect_timeout=1.0
    )


class LinkCache:
    """Cache-aside lookup of code -> url. Any Redis failure degrades to a cache miss."""

    def __init__(self, client: redis.Redis | None, ttl_seconds: int):
        self.client = client
        self.ttl = ttl_seconds

    @staticmethod
    def key(code: str) -> str:
        return f"link:{code}"

    def get(self, code: str) -> str | None:
        if self.client is None:
            return None
        try:
            return self.client.get(self.key(code))
        except redis.RedisError:
            return None

    def set(self, code: str, url: str, seconds_left: float) -> None:
        """Cache for at most the cache TTL and never past the link's own expiry."""
        if self.client is None:
            return
        ttl = min(self.ttl, int(seconds_left))
        if ttl <= 0:
            return
        try:
            self.client.set(self.key(code), url, ex=ttl)
        except redis.RedisError:
            pass
