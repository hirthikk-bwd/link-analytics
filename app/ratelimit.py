"""Token-bucket rate limiter. One Lua call per decision, so it is atomic and costs one Redis op."""
import time

import redis

_SCRIPT = """
local capacity = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local data = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil then
  tokens = capacity
  ts = now
end
tokens = math.min(capacity, tokens + math.max(0, now - ts) * rate)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now))
redis.call('EXPIRE', KEYS[1], math.ceil(capacity / rate) + 1)
return allowed
"""


class TokenBucket:
    """Allows `per_minute` requests per key on average, with bursts up to `per_minute`."""

    def __init__(self, client: redis.Redis | None, name: str, per_minute: int):
        self.client = client
        self.name = name
        self.capacity = per_minute
        self.rate = per_minute / 60.0
        self._script = client.register_script(_SCRIPT) if client is not None else None

    def allow(self, key: str, now: float | None = None) -> bool:
        if self._script is None:
            return True
        try:
            result = self._script(
                keys=[f"rl:{self.name}:{key}"],
                args=[self.capacity, self.rate, now if now is not None else time.time()],
            )
        except redis.RedisError:
            return True  # fail open: a Redis outage must not take redirects down
        return bool(result)
