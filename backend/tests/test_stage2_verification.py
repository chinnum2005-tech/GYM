"""Second-stage production readiness verification tests."""

import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.models.entities import Membership, MembershipPlan, Payment
from app.models.enums import MembershipRequestStatus, PaymentConfirmationStatus, PaymentStatus


# ---------------------------------------------------------------------------
# 1. Production Secrets, Seed Passwords & Cookie Policy Validation
# ---------------------------------------------------------------------------
def test_production_config_rejects_default_seed_passwords_and_insecure_samesite():
    # Default SEED_OWNER_PASSWORD rejected
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 64,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=True,
            COOKIE_SAMESITE="none",
            DEBUG=False,
            ENFORCE_OWNER_2FA=True,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["https://app.example.com"],
            SEED_OWNER_PASSWORD="ChangeMe@Owner123!",
            SEED_STAFF_PASSWORD="Unique!StaffPassword#2026",
        )

    # SEED_STAFF_PASSWORD is no longer required in production (staff seeding disabled)
    s_no_staff = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 64,
        OTP_DEV_LOG_ONLY=False,
        COOKIE_SECURE=True,
        COOKIE_SAMESITE="none",
        DEBUG=False,
        ENFORCE_OWNER_2FA=True,
        DATABASE_URL="postgresql://u:p@host:5432/db",
        CORS_ORIGINS=["https://app.example.com"],
        SEED_OWNER_PASSWORD="Unique!OwnerPassword#2026",
        REDIS_URL="redis://localhost:6379/0",
        FILE_ENCRYPTION_KEY="f" * 44,
        AWS_ENDPOINT_URL_S3="https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech",
        AWS_ACCESS_KEY_ID="nak_live_test",
        AWS_SECRET_ACCESS_KEY="test-secret",
        NEON_BUCKET_NAME="md-fitness-private",
    )
    assert s_no_staff.SEED_OWNER_PASSWORD == "Unique!OwnerPassword#2026"

    # COOKIE_SAMESITE='none' without COOKIE_SECURE=True rejected
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 64,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=False,
            COOKIE_SAMESITE="none",
            DEBUG=False,
            ENFORCE_OWNER_2FA=True,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["https://app.example.com"],
            SEED_OWNER_PASSWORD="Unique!OwnerPassword#2026",
            SEED_STAFF_PASSWORD="Unique!StaffPassword#2026",
        )

    # Valid hardened production config passes
    valid = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 64,
        OTP_DEV_LOG_ONLY=False,
        COOKIE_SECURE=True,
        COOKIE_SAMESITE="none",
        DEBUG=False,
        ENFORCE_OWNER_2FA=True,
        DATABASE_URL="postgresql://u:p@host:5432/db",
        CORS_ORIGINS=["https://app.example.com"],
        SEED_OWNER_PASSWORD="Unique!OwnerPassword#2026",
        SEED_STAFF_PASSWORD="Unique!StaffPassword#2026",
        REDIS_URL="redis://localhost:6379/0",
        FILE_ENCRYPTION_KEY="f" * 44,
        AWS_ENDPOINT_URL_S3="https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech",
        AWS_ACCESS_KEY_ID="nak_live_test",
        AWS_SECRET_ACCESS_KEY="test-secret",
        NEON_BUCKET_NAME="md-fitness-private",
    )
    assert valid.COOKIE_SECURE is True
    assert valid.COOKIE_SAMESITE == "none"

    # Production with DISTRIBUTED_RATE_LIMITING=True REQUIRES a valid REDIS_URL
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 64,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=True,
            COOKIE_SAMESITE="none",
            DEBUG=False,
            ENFORCE_OWNER_2FA=True,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["https://app.example.com"],
            SEED_OWNER_PASSWORD="Unique!OwnerPassword#2026",
            SEED_STAFF_PASSWORD="Unique!StaffPassword#2026",
            DISTRIBUTED_RATE_LIMITING=True,
            REDIS_URL="",
        )


# ---------------------------------------------------------------------------
# 2. Redis Distributed Rate Limiter Backend + Graceful Fallback
# ---------------------------------------------------------------------------
def test_redis_rate_limiter_distributed_window_and_blocking():
    limiter = SlidingWindowRateLimiter()
    fake_redis = MagicMock()
    # The script returns 1 when the request is recorded and 0 when the window is full.
    fake_redis.eval.side_effect = [1, 0]
    fake_redis.ttl.return_value = 42

    with patch.object(limiter, "_get_redis", return_value=fake_redis):
        assert limiter.backend == "redis"
        limiter.check("login:1.2.3.4", max_requests=2, window_seconds=60)
        with pytest.raises(HTTPException) as exc_info:
            limiter.check("login:1.2.3.4", max_requests=2, window_seconds=60)
        assert exc_info.value.status_code == 429

        limiter.block("otp:9999999999", 60)
        fake_redis.setex.assert_called_once_with("rl:block:otp:9999999999", 60, "1")
        with pytest.raises(HTTPException) as blk_exc:
            limiter.check_blocked("otp:9999999999")
        assert blk_exc.value.status_code == 429
        assert "42" in blk_exc.value.detail


def test_redis_rate_limiter_falls_back_to_memory_when_unreachable(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
    get_settings.cache_clear()
    try:
        limiter = SlidingWindowRateLimiter()
        assert limiter.backend == "memory"
        limiter.check("fallback:ip", max_requests=1, window_seconds=60)
        with pytest.raises(HTTPException) as exc_info:
            limiter.check("fallback:ip", max_requests=1, window_seconds=60)
        assert exc_info.value.status_code == 429
    finally:
        monkeypatch.setenv("REDIS_URL", "")
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 3. Production Cookie Attributes, CSRF Origin Check & CORS Preflight
# ---------------------------------------------------------------------------
def test_cookie_attributes_csrf_origin_blocking_and_cors(client, monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("COOKIE_SAMESITE", "none")
    get_settings.cache_clear()
    try:
        from tests.conftest import register_and_verify

        reg = register_and_verify(
            client,
            {
                "full_name": "Cookie User",
                "email": "cookie@test.com",
                "phone": "9600000001",
                "password": "StrongPassword@123",
            },
        )
        set_cookie = reg.headers.get("set-cookie", "").lower()
        assert "refresh_token=" in set_cookie
        assert "httponly" in set_cookie
        assert "secure" in set_cookie
        assert "samesite=none" in set_cookie
        assert "path=/api/v1/auth" in set_cookie

        raw_refresh = reg.cookies.get("refresh_token")

        # Malicious cross-origin CSRF attempt on cookie-authenticated /refresh -> 403
        # (Pass cookie explicitly since TestClient uses http://testserver while cookie has Secure flag.)
        csrf_refresh = client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "https://evil-attacker.example"},
            cookies={"refresh_token": raw_refresh},
            json={},
        )
        assert csrf_refresh.status_code == 403

        # Malicious cross-origin CSRF attempt on cookie-authenticated /logout -> 403
        csrf_logout = client.post(
            "/api/v1/auth/logout",
            headers={"Origin": "https://evil-attacker.example"},
            cookies={"refresh_token": raw_refresh},
            json={},
        )
        assert csrf_logout.status_code == 403

        # Trusted origin on /refresh succeeds -> 200
        ok_refresh = client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "http://localhost:5173"},
            cookies={"refresh_token": raw_refresh},
            json={},
        )
        assert ok_refresh.status_code == 200

        # CORS preflight: trusted allowed, untrusted denied
        preflight_ok = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type",
            },
        )
        assert preflight_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert preflight_ok.headers.get("access-control-allow-credentials") == "true"

        preflight_bad = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "https://evil-attacker.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight_bad.headers.get("access-control-allow-origin") is None
    finally:
        monkeypatch.setenv("COOKIE_SECURE", "false")
        monkeypatch.setenv("COOKIE_SAMESITE", "lax")
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 5. Production Fail-Closed Redis, /health Redis Check & Multi-Worker Sharing
# ---------------------------------------------------------------------------
def test_production_redis_unavailable_fails_closed_no_memory_fallback(client, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DISTRIBUTED_RATE_LIMITING", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
    monkeypatch.setenv("SECRET_KEY", "x" * 64)
    monkeypatch.setenv("OTP_DEV_LOG_ONLY", "false")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("ENFORCE_OWNER_2FA", "true")
    monkeypatch.setenv("SEED_OWNER_PASSWORD", "Unique!OwnerPassword#2026")
    monkeypatch.setenv("SEED_STAFF_PASSWORD", "Unique!StaffPassword#2026")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host:5432/db")
    monkeypatch.setenv("FILE_ENCRYPTION_KEY", "f" * 44)
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "nak_live_test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setenv("NEON_BUCKET_NAME", "md-fitness-private")
    get_settings.cache_clear()
    try:
        limiter = SlidingWindowRateLimiter()
        with pytest.raises(HTTPException) as exc1:
            limiter.check("login:1.2.3.4", max_requests=5, window_seconds=60)
        assert exc1.value.status_code == 503

        with pytest.raises(HTTPException) as exc2:
            limiter.check_blocked("otp_block:9999999999")
        assert exc2.value.status_code == 503

        with pytest.raises(HTTPException) as exc3:
            limiter.block("otp_block:9999999999", 60)
        assert exc3.value.status_code == 503

        # /health reports 503 degraded and NEVER leaks REDIS_URL
        health = client.get("/health")
        assert health.status_code == 503
        body = health.json()
        assert body["status"] == "degraded"
        assert body["redis"] == "unreachable"
        assert "6399" not in json.dumps(body)
        assert "redis://" not in json.dumps(body)
    finally:
        monkeypatch.setenv("ENVIRONMENT", "testing")
        monkeypatch.setenv("REDIS_URL", "")
        monkeypatch.setenv("COOKIE_SECURE", "false")
        monkeypatch.setenv("ENFORCE_OWNER_2FA", "false")
        monkeypatch.setenv("DATABASE_URL", "sqlite://")
        get_settings.cache_clear()


class _SharedFakeRedis:
    """In-memory multi-worker stand-in implementing the Redis subset used by SlidingWindowRateLimiter."""

    def __init__(self):
        self.zsets: dict[str, dict[str, float]] = {}
        self.blocks: dict[str, int] = {}

    def ping(self):
        return True

    def setex(self, key: str, ttl: int, _val: str):
        self.blocks[key] = ttl

    def ttl(self, key: str) -> int:
        return self.blocks.get(key, -2)

    def pipeline(self, transaction: bool = True):
        return _SharedFakePipeline(self)

    def eval(self, _script, _numkeys, key, cutoff, limit, score, member, _ttl):
        window = self.zsets.setdefault(key, {})
        for old in [m for m, s in window.items() if s <= cutoff]:
            del window[old]
        if len(window) >= int(limit):
            return 0
        window[member] = score
        return 1


class _SharedFakePipeline:
    def __init__(self, store: _SharedFakeRedis):
        self.store = store
        self.ops = []

    def zremrangebyscore(self, key: str, min_score: float, max_score: float):
        self.ops.append(("zremrangebyscore", key, min_score, max_score))
        return self

    def zcard(self, key: str):
        self.ops.append(("zcard", key))
        return self

    def zadd(self, key: str, mapping: dict[str, float]):
        self.ops.append(("zadd", key, mapping))
        return self

    def expire(self, key: str, _ttl: int):
        self.ops.append(("expire", key))
        return self

    def execute(self):
        results = []
        for op in self.ops:
            if op[0] == "zremrangebyscore":
                _, key, lo, hi = op
                z = self.store.zsets.setdefault(key, {})
                removed = [m for m, s in z.items() if lo <= s <= hi]
                for m in removed:
                    z.pop(m, None)
                results.append(len(removed))
            elif op[0] == "zcard":
                results.append(len(self.store.zsets.get(op[1], {})))
            elif op[0] == "zadd":
                self.store.zsets.setdefault(op[1], {}).update(op[2])
                results.append(len(op[2]))
            elif op[0] == "expire":
                results.append(True)
        self.ops.clear()
        return results


def test_multiple_workers_share_rate_limits_and_blocks():
    shared = _SharedFakeRedis()
    worker_1 = SlidingWindowRateLimiter()
    worker_2 = SlidingWindowRateLimiter()

    with (
        patch.object(worker_1, "_get_redis", return_value=shared),
        patch.object(worker_2, "_get_redis", return_value=shared),
    ):
        # Worker 1 consumes request 1 of 2; Worker 2 consumes request 2 of 2
        worker_1.check("login:shared-ip", max_requests=2, window_seconds=60)
        worker_2.check("login:shared-ip", max_requests=2, window_seconds=60)

        # Next attempt hitting EITHER worker is blocked with 429
        with pytest.raises(HTTPException) as exc1:
            worker_1.check("login:shared-ip", max_requests=2, window_seconds=60)
        assert exc1.value.status_code == 429

        # Abuse block written by Worker 1 immediately blocks Worker 2
        worker_1.block("otp_block:9999990000", 120)
        with pytest.raises(HTTPException) as exc2:
            worker_2.check_blocked("otp_block:9999990000")
        assert exc2.value.status_code == 429


# ---------------------------------------------------------------------------
# 6. Database-Level Single OWNER Constraint
# ---------------------------------------------------------------------------
def test_database_enforces_single_owner_account(db_session):
    from sqlalchemy.exc import IntegrityError
    from app.core.security import hash_password
    from app.models.entities import User
    from app.models.enums import UserRole

    # conftest already creates 1 OWNER; inserting a 2nd OWNER must fail at DB constraint level!
    dup_owner = User(
        email="second-owner@test.gym",
        phone="9000009999",
        password_hash=hash_password("AnotherStrong@123"),
        role=UserRole.OWNER,
        is_active=True,
    )
    db_session.add(dup_owner)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Multiple STAFF / CUSTOMER accounts remain allowed
    staff2 = User(
        email="second-staff@test.gym",
        phone="9000009998",
        password_hash=hash_password("AnotherStrong@123"),
        role=UserRole.STAFF,
        is_active=True,
    )
    db_session.add(staff2)
    db_session.commit()
    assert staff2.id is not None


# ---------------------------------------------------------------------------
# 7. Cross-Instance Owner Session Revocation & Hardened CSRF Checks
# ---------------------------------------------------------------------------
def test_cross_instance_owner_session_revocation(client, db_session):
    from sqlalchemy.orm import sessionmaker

    login_r = client.post(
        "/api/v1/auth/login",
        json={"identifier": "owner@test.gym", "password": "OwnerPass@123", "portal": "admin"},
    )
    assert login_r.status_code == 200
    tok = login_r.json()["access_token"]
    rt = login_r.cookies.get("refresh_token")
    headers = {"Authorization": f"Bearer {tok}"}

    # Simulate Worker A revoking all sessions
    assert client.post("/api/v1/auth/logout-all", headers=headers).status_code == 200

    # Simulate Worker B reading from a brand-new SQLAlchemy session against the same DB
    FreshSession = sessionmaker(bind=db_session.get_bind())
    b_session = FreshSession()
    try:
        from app.models.entities import RefreshToken, User

        owner = b_session.scalar(select(User).where(User.email == "owner@test.gym"))
        assert owner.token_version >= 1
        active_rts = b_session.scalars(
            select(RefreshToken).where(RefreshToken.user_id == owner.id, RefreshToken.revoked_at.is_(None))
        ).all()
        assert active_rts == []
    finally:
        b_session.close()

    # Old access token and refresh token are rejected immediately
    assert client.get("/api/v1/admin/dashboard", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt}).status_code == 401


def test_csrf_referer_and_missing_headers_blocked_in_production(client, monkeypatch):
    from tests.conftest import register_and_verify

    reg = register_and_verify(
        client,
        {
            "full_name": "Csrf User",
            "email": "csrf2@test.com",
            "phone": "9622222222",
            "password": "StrongPassword@123",
        },
    )
    raw_refresh = reg.cookies.get("refresh_token")
    client.cookies.clear()
    client.cookies.set("refresh_token", raw_refresh)

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SECRET_KEY", "x" * 64)
    monkeypatch.setenv("OTP_DEV_LOG_ONLY", "false")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("ENFORCE_OWNER_2FA", "true")
    monkeypatch.setenv("SEED_OWNER_PASSWORD", "Unique!OwnerPassword#2026")
    monkeypatch.setenv("SEED_STAFF_PASSWORD", "Unique!StaffPassword#2026")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host:5432/db")
    monkeypatch.setenv("FILE_ENCRYPTION_KEY", "f" * 44)
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "nak_live_test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setenv("NEON_BUCKET_NAME", "md-fitness-private")
    get_settings.cache_clear()
    try:
        # Bad Referer without Origin -> 403
        r_bad_ref = client.post(
            "/api/v1/auth/refresh",
            headers={"Referer": "https://evil.example/form.html"},
            json={},
        )
        assert r_bad_ref.status_code == 403

        # Missing Origin, Referer, and X-Requested-With -> 403
        r_no_hdr = client.post("/api/v1/auth/refresh", json={})
        assert r_no_hdr.status_code == 403
    finally:
        client.cookies.clear()
        monkeypatch.setenv("ENVIRONMENT", "testing")
        monkeypatch.setenv("REDIS_URL", "")
        monkeypatch.setenv("COOKIE_SECURE", "false")
        monkeypatch.setenv("ENFORCE_OWNER_2FA", "false")
        monkeypatch.setenv("DATABASE_URL", "sqlite://")
        get_settings.cache_clear()
