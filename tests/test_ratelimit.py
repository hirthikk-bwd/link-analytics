import fakeredis

from app.ratelimit import TokenBucket


def make(per_minute=6):
    return TokenBucket(fakeredis.FakeRedis(decode_responses=True), "t", per_minute)


def test_allows_burst_then_blocks():
    bucket = make(6)
    results = [bucket.allow("ip", now=1000.0) for _ in range(8)]
    assert results == [True] * 6 + [False] * 2


def test_refills_over_time():
    bucket = make(6)  # 0.1 token/second
    for _ in range(6):
        bucket.allow("ip", now=1000.0)
    assert not bucket.allow("ip", now=1000.0)
    assert bucket.allow("ip", now=1010.0)  # 10 s later, one token back
    assert not bucket.allow("ip", now=1010.0)


def test_keys_are_independent():
    bucket = make(1)
    assert bucket.allow("a", now=1.0)
    assert bucket.allow("b", now=1.0)
    assert not bucket.allow("a", now=1.0)


def test_disabled_without_redis_allows_everything():
    bucket = TokenBucket(None, "t", 1)
    assert all(bucket.allow("x") for _ in range(50))
