"""Rate limiter against a real Redis server.

Skipped unless TEST_REDIS_URL is set, so a skip here means "not verified".
"""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.rate_limit import SlidingWindowRateLimiter, get_settings

REDIS_URL = os.environ.get("TEST_REDIS_URL", "")
pytestmark = pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL not set: Redis not verified")


@pytest.fixture()
def limiter(monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "REDIS_URL", REDIS_URL)
    monkeypatch.setattr(cfg, "DISTRIBUTED_RATE_LIMITING", True)
    monkeypatch.setattr(cfg, "ENVIRONMENT", "production")
    return SlidingWindowRateLimiter()


def _status(call) -> int:
    try:
        call()
    except HTTPException as exc:
        return exc.status_code
    return 200


def test_parallel_requests_cannot_exceed_the_limit(limiter):
    key = f"it:{uuid4().hex}"
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda _: _status(lambda: limiter.check(key, 5, 60)), range(40)))
    assert codes.count(200) == 5 and codes.count(429) == 35, codes
    rc = limiter._get_redis()
    assert 0 < rc.ttl(f"rl:win:{key}") <= 65


def test_block_is_shared_between_instances_and_expires(limiter):
    key = f"it:{uuid4().hex}"
    limiter.block(key, 30)
    assert _status(lambda: SlidingWindowRateLimiter().check_blocked(key)) == 429
    assert 0 < limiter._get_redis().ttl(f"rl:block:{key}") <= 30


def test_unreachable_redis_fails_closed(limiter, monkeypatch):
    monkeypatch.setattr(get_settings(), "REDIS_URL", "redis://127.0.0.1:1/0")
    assert _status(lambda: limiter.check("it:down", 5, 60)) == 503
