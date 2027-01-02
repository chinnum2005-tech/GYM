import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.core.config import INSECURE_DEFAULT_SECRET, Settings
from app.core.database import Base
from app.models.entities import MembershipPlan, Payment, Registration, User
from app.models.enums import PaymentMethod, PaymentStatus, RegistrationStatus
from app.services.seed import _validate_seed_password
from tests.conftest import login_token


def test_production_config_rejects_insecure_defaults():
    # Default SECRET_KEY must fail in production
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=INSECURE_DEFAULT_SECRET,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=True,
            DEBUG=False,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["https://app.example.com"],
        )

    # SQLite must fail in production
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="a" * 48,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=True,
            DEBUG=False,
            DATABASE_URL="sqlite:///./prod.db",
            CORS_ORIGINS=["https://app.example.com"],
        )

    # OTP_DEV_LOG_ONLY=True must fail in production
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="a" * 48,
            OTP_DEV_LOG_ONLY=True,
            COOKIE_SECURE=True,
            DEBUG=False,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["https://app.example.com"],
        )

    # Wildcard CORS must fail in production
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="a" * 48,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=True,
            DEBUG=False,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["*"],
        )

    # Valid production settings pass and normalize postgres://
    ok = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 64,
        OTP_DEV_LOG_ONLY=False,
        COOKIE_SECURE=True,
        DEBUG=False,
        ENFORCE_OWNER_2FA=True,
        SEED_OWNER_PASSWORD="Unique!OwnerPassword#2026",
        SEED_STAFF_PASSWORD="Unique!StaffPassword#2026",
        REDIS_URL="redis://localhost:6379/0",
        DATABASE_URL="postgres://u:p@host:5432/db",
        CORS_ORIGINS="https://gym.example.com,https://admin.gym.example.com",
        FILE_ENCRYPTION_KEY="f" * 44,
        AWS_ENDPOINT_URL_S3="https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech",
        AWS_ACCESS_KEY_ID="nak_live_test",
        AWS_SECRET_ACCESS_KEY="test-secret",
        NEON_BUCKET_NAME="md-fitness-private",
    )
    assert ok.DATABASE_URL == "postgresql+psycopg2://u:p@host:5432/db"
    assert ok.CORS_ORIGINS == ["https://gym.example.com", "https://admin.gym.example.com"]


def test_seed_refuses_default_passwords_in_production():
    with pytest.raises(RuntimeError):
        _validate_seed_password("SEED_OWNER_PASSWORD", "ChangeMe@Owner123!", True)
    with pytest.raises(RuntimeError):
        _validate_seed_password("SEED_STAFF_PASSWORD", "short", True)
    # Strong password succeeds
    _validate_seed_password("SEED_OWNER_PASSWORD", "Str0ng!Prod#Password2026", True)


def test_postgresql_ddl_compiles_cleanly():
    import app.models  # noqa: F401
    pg_dialect = postgresql.dialect()
    tables = list(Base.metadata.sorted_tables)
    assert len(tables) == 25
    for table in tables:
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert "CREATE TABLE" in ddl
        for idx in table.indexes:
            idx_ddl = str(CreateIndex(idx).compile(dialect=pg_dialect))
            assert "CREATE" in idx_ddl


def test_otp_verify_blocks_unauthenticated_and_cross_account(client):
    from tests.conftest import register_and_verify

    r1 = register_and_verify(
        client,
        {"full_name": "Alice", "email": "alice@test.com", "phone": "9111111111", "password": "Password@123"},
    )
    r2 = register_and_verify(
        client,
        {"full_name": "Bob", "email": "bob@test.com", "phone": "9222222222", "password": "Password@123"},
    )
    alice_token = r1.json()["access_token"]

    # Unauthenticated VERIFY_MOBILE must return 401
    unauth = client.post(
        "/api/v1/auth/verify-otp",
        json={"target": "9222222222", "code": "123456", "purpose": "VERIFY_MOBILE"},
    )
    assert unauth.status_code == 401

    # Alice trying to verify Bob's phone must return 403
    cross = client.post(
        "/api/v1/auth/verify-otp",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"target": "9222222222", "code": "123456", "purpose": "VERIFY_MOBILE"},
    )
    assert cross.status_code == 403


def test_admin_input_validation_csv_sanitization_and_offline_guards(client):
    owner_headers = {"Authorization": f"Bearer {login_token(client, 'owner@test.gym', 'OwnerPass@123', 'admin')}"}
    staff_headers = {"Authorization": f"Bearer {login_token(client, 'staff@test.gym', 'StaffPass@123', 'admin')}"}

    # 1. Invalid enum query params return 400 (never 500)
    assert client.get("/api/v1/admin/payments?status=BOGUS", headers=owner_headers).status_code == 400
    assert client.get("/api/v1/admin/memberships?status=BOGUS", headers=owner_headers).status_code == 400
    assert client.get("/api/v1/admin/registrations?status=BOGUS", headers=owner_headers).status_code == 400

    # 2. SPECIFIC_USERS notification with empty user_ids returns 400 (never broadcasts to all)
    assert (
        client.post(
            "/api/v1/admin/notifications/send",
            headers=owner_headers,
            json={"title": "Test", "message": "Hello world", "audience": "SPECIFIC_USERS", "user_ids": []},
        ).status_code
        == 400
    )

    # 3. Malicious Maps embed URL blocked
    assert (
        client.put(
            "/api/v1/admin/settings",
            headers=owner_headers,
            json={"google_maps_embed_url": "javascript:alert(1)"},
        ).status_code
        == 422
    )

    # 4. Coupon update validates percentage <= 100
    now = datetime.now(timezone.utc)
    c = client.post(
        "/api/v1/admin/coupons",
        headers=owner_headers,
        json={
            "code": "TEST15",
            "name": "Test 15",
            "discount_type": "PERCENTAGE",
            "discount_value": 15,
            "start_date": now.isoformat(),
            "end_date": (now + timedelta(days=5)).isoformat(),
        },
    ).json()
    assert (
        client.put(
            f"/api/v1/admin/coupons/{c['id']}",
            headers=owner_headers,
            json={"discount_value": 150},
        ).status_code
        == 400
    )

    # 5. CSV formula injection sanitized & staff blocked from CSV export / settings / audit logs / refunds
    from tests.conftest import register_and_verify

    cust = register_and_verify(
        client,
        {"full_name": "=CMD|' /C calc'!A0", "email": "evil@test.com", "phone": "9555555555", "password": "Password@123"},
    )
    cust_headers = {"Authorization": f"Bearer {cust.json()['access_token']}"}
    plan_id = client.get("/api/v1/plans").json()[0]["id"]
    reg = client.post("/api/v1/registrations", headers=cust_headers, json={"plan_id": plan_id}).json()
    pay = client.post("/api/v1/payments/offline-request", headers=cust_headers, json={"registration_id": reg["id"], "payment_method": "CASH_AT_GYM"}).json()

    # Confirm via staff
    assert (
        client.post(
            f"/api/v1/admin/payments/{pay['id']}/confirm-offline",
            headers=staff_headers,
            json={"offline_reference": "CASH-999"},
        ).status_code
        == 200
    )
    # Double-confirming must fail (409 Conflict)
    assert (
        client.post(
            f"/api/v1/admin/payments/{pay['id']}/confirm-offline",
            headers=staff_headers,
            json={"offline_reference": "CASH-999-DUP"},
        ).status_code
        == 409
    )
    # Staff blocked from CSV export, audit logs, refunds, settings
    assert client.get("/api/v1/admin/reports/export.csv", headers=staff_headers).status_code == 403
    assert client.get("/api/v1/admin/audit-logs", headers=staff_headers).status_code == 403
    assert client.get("/api/v1/admin/settings", headers=staff_headers).status_code == 403
    assert client.post(f"/api/v1/admin/payments/{pay['id']}/refund", headers=staff_headers, json={"reason": "No"}).status_code == 403

    # Owner CSV export prefixes formula with single quote
    csv_resp = client.get("/api/v1/admin/reports/export.csv", headers=owner_headers)
    assert csv_resp.status_code == 200
    assert "'=CMD" in csv_resp.text

    # Health check verifies DB connectivity
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["database"] == "connected"
