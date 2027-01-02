import logging
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def is_strict_distributed() -> bool:
    """In production with distributed rate limiting enabled, Redis is mandatory (fail-closed)."""
    cfg = get_settings()
    return cfg.is_production and bool(cfg.DISTRIBUTED_RATE_LIMITING)


# Trim, count and record in one server-side step so parallel requests cannot all pass the check.
_SLIDING_WINDOW_LUA = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, ARGV[1])
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[4])
redis.call('EXPIRE', KEYS[1], ARGV[5])
return 1
"""


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter with Redis distributed backend.

    - In production (DISTRIBUTED_RATE_LIMITING=true), Redis is MANDATORY: if Redis is
      missing or unreachable during check/block/check_blocked, raises HTTP 503 Service
      Unavailable (fail-closed) rather than silently falling back to in-memory limits.
    - In non-production (development/testing) when REDIS_URL is unset or unreachable,
      falls back gracefully to an in-memory sliding window.
    """

    def __init__(self, max_keys: int = 10_000) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._blocks: dict[str, float] = {}
        self._max_keys = max_keys
        self._lock = Lock()
        self._redis = None
        self._redis_url_checked: str | None = None

    def _get_redis(self, *, fail_closed: bool = False):
        cfg = get_settings()
        url = (cfg.REDIS_URL or "").strip()
        if not url:
            self._redis = None
            self._redis_url_checked = ""
            if fail_closed:
                logger.error("Redis rate limiter required in production but REDIS_URL is unset.")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Security rate-limiting service is temporarily unavailable.",
                )
            return None

        if self._redis is not None and self._redis_url_checked == url:
            return self._redis

        try:
            import redis

            client = redis.Redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            client.ping()
            self._redis = client
            self._redis_url_checked = url
            logger.info("Rate limiter connected to Redis distributed backend.")
            return client
        except Exception as exc:
            self._redis = None
            self._redis_url_checked = url
            if fail_closed:
                logger.error("Redis rate limiter unavailable in production (%s); failing closed.", type(exc).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Security rate-limiting service is temporarily unavailable.",
                ) from exc
            logger.warning("Redis rate limiter unavailable (%s); falling back to in-memory (non-prod only).", type(exc).__name__)
            return None

    def ping(self) -> tuple[bool, str]:
        """Return (ok, status_label) for /health checks without ever exposing REDIS_URL."""
        cfg = get_settings()
        url = (cfg.REDIS_URL or "").strip()
        if not url:
            if is_strict_distributed():
                return False, "unconfigured"
            return True, "not_configured"
        try:
            rc = self._get_redis(fail_closed=False)
            if rc is None:
                return False, "unreachable"
            rc.ping()
            return True, "connected"
        except Exception:
            self._redis = None
            return False, "unreachable"

    @property
    def backend(self) -> str:
        if is_strict_distributed():
            return "redis" if self._get_redis(fail_closed=False) is not None else "unavailable"
        return "redis" if self._get_redis(fail_closed=False) is not None else "memory"

    def _handle_redis_error(self, exc: Exception, strict: bool) -> None:
        self._redis = None
        if strict:
            logger.error("Redis operation failed in production (%s); failing closed.", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Security rate-limiting service is temporarily unavailable.",
            ) from exc
        logger.warning("Redis operation failed (%s); falling back to in-memory (non-prod only).", type(exc).__name__)

    def block(self, key: str, duration_seconds: int) -> None:
        safe_key = key[:200]
        ttl = max(1, int(duration_seconds))
        strict = is_strict_distributed()
        rc = self._get_redis(fail_closed=strict)
        if rc is not None:
            try:
                rc.setex(f"rl:block:{safe_key}", ttl, "1")
                return
            except Exception as exc:
                self._handle_redis_error(exc, strict)
        until = time.monotonic() + ttl
        with self._lock:
            self._blocks[safe_key] = until

    def check_blocked(self, key: str) -> None:
        safe_key = key[:200]
        strict = is_strict_distributed()
        rc = self._get_redis(fail_closed=strict)
        if rc is not None:
            try:
                ttl = rc.ttl(f"rl:block:{safe_key}")
            except Exception as exc:
                self._handle_redis_error(exc, strict)
                ttl = 0
            else:
                if ttl and ttl > 0:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Temporarily blocked due to repeated attempts. Try again in {int(ttl)} seconds.",
                    )
                return

        now = time.monotonic()
        with self._lock:
            until = self._blocks.get(safe_key)
            if until is None:
                return
            if now >= until:
                self._blocks.pop(safe_key, None)
                return
            wait = max(1, int(until - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Temporarily blocked due to repeated attempts. Try again in {wait} seconds.",
            )

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        safe_key = key[:200]
        strict = is_strict_distributed()
        rc = self._get_redis(fail_closed=strict)
        if rc is not None:
            try:
                now_ms = int(time.time() * 1000)
                window_ms = int(window_seconds * 1000)
                rkey = f"rl:win:{safe_key}"
                member = f"{now_ms}:{time.perf_counter_ns()}"
                allowed = rc.eval(
                    _SLIDING_WINDOW_LUA,
                    1,
                    rkey,
                    now_ms - window_ms,
                    max_requests,
                    now_ms,
                    member,
                    max(1, int(window_seconds) + 5),
                )
                if not int(allowed):
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Too many requests. Please try again shortly.",
                    )
                return
            except HTTPException:
                raise
            except Exception as exc:
                self._handle_redis_error(exc, strict)

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if len(self._hits) > self._max_keys:
                stale_keys = [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]
                for k in stale_keys:
                    self._hits.pop(k, None)
            dq = self._hits[safe_key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please try again shortly.",
                )
            dq.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._blocks.clear()
        rc = self._get_redis(fail_closed=False)
        if rc is not None:
            try:
                for pattern in ("rl:win:*", "rl:block:*"):
                    keys = list(rc.scan_iter(match=pattern, count=200))
                    if keys:
                        rc.delete(*keys)
            except Exception:
                self._redis = None


rate_limiter = SlidingWindowRateLimiter()


def client_ip(request: Request) -> str:
    """Client address for rate limits and audit logs.

    X-Forwarded-For is client-controlled except for the entries appended by our own
    proxies, so only the Nth entry from the right is used (N = TRUSTED_PROXY_COUNT).
    """
    hops = get_settings().TRUSTED_PROXY_COUNT
    if hops > 0:
        parts = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
        if len(parts) >= hops:
            return parts[-hops][:64]
    return request.client.host if request.client else "unknown"
