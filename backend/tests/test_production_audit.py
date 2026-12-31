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
        DATABASE_URL="postgres://u:p@host:5432/db",
        CORS_ORIGINS="https://gym.example.com,https://admin.gym.example.com",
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
    assert len(tables) == 22
    for table in tables:
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert "CREATE TABLE" in ddl
        for idx in table.indexes:
            idx_ddl = str(CreateIndex(idx).compile(dialect=pg_dialect))
            assert "CREATE" in idx_ddl


def test_otp_verify_blocks_unauthenticated_and_cross_account(client):
    r1 = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Alice", "email": "alice@test.com", "phone": "9111111111", "password": "Password@123"},
    )
    r2 = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Bob", "email": "bob@test.com", "phone": "9222222222", "password": "Password@123"},
    )
    assert r1.status_code == 201 and r2.status_code == 201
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


def test_webhook_amount_mismatch_refund_guard_and_sha256_dedup(client, db_session):
    reg_user = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Zoya", "email": "zoya@test.com", "phone": "9333333333", "password": "Password@123"},
    )
    assert reg_user.status_code == 201
    user = db_session.scalar(select(User).where(User.email == "zoya@test.com"))
    plan = db_session.scalar(select(MembershipPlan))

    reg = Registration(
        registration_number="REG-WH-001",
        user_id=user.id,
        plan_id=plan.id,
        full_name="Zoya",
        email="zoya@test.com",
        phone="9333333333",
        plan_name_snapshot=plan.name,
        duration_days_snapshot=plan.duration_days,
        original_price=Decimal("1500.00"),
        discount_amount=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=RegistrationStatus.PENDING_PAYMENT,
    )
    db_session.add(reg)
    db_session.flush()
    payment = Payment(
        receipt_number="RCP-WH-001",
        registration_id=reg.id,
        user_id=user.id,
        amount=Decimal("1500.00"),
        currency="INR",
        payment_method=PaymentMethod.RAZORPAY,
        status=PaymentStatus.CREATED,
        gateway_order_id="order_wh_001",
    )
    db_session.add(payment)
    db_session.commit()

    def sign(body: bytes) -> str:
        return hmac.new(b"rzp_webhook_secret_789", body, hashlib.sha256).hexdigest()

    # 1. Forged signature rejected
    bad_body = b'{"event":"payment.captured"}'
    assert (
        client.post(
            "/api/v1/webhooks/razorpay",
            content=bad_body,
            headers={"X-Razorpay-Signature": "bad"},
        ).status_code
        == 400
    )

    # 2. Tampered amount (100 paise instead of 150000 paise) rejected
    low_amt = json.dumps({
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": "pay_low", "order_id": "order_wh_001", "amount": 100}}},
    }).encode("utf-8")
    r_low = client.post("/api/v1/webhooks/razorpay", content=low_amt, headers={"X-Razorpay-Signature": sign(low_amt)})
    assert r_low.status_code == 200
    assert r_low.json()["status"] == "rejected"
    db_session.refresh(payment)
    assert payment.status == PaymentStatus.CREATED

    # 3. Exact amount succeeds AND replay without X-Razorpay-Event-Id is deduplicated
    good_body = json.dumps({
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": "pay_ok_1", "order_id": "order_wh_001", "amount": 150000}}},
    }).encode("utf-8")
    r1 = client.post("/api/v1/webhooks/razorpay", content=good_body, headers={"X-Razorpay-Signature": sign(good_body)})
    r2 = client.post("/api/v1/webhooks/razorpay", content=good_body, headers={"X-Razorpay-Signature": sign(good_body)})
    assert r1.json()["status"] == "processed"
    assert r2.json()["status"] == "duplicate_ignored"

    # 4. Refund webhook transitions to REFUNDED; subsequent captured webhook cannot revert to SUCCESS
    ref_body = json.dumps({
        "event": "refund.processed",
        "payload": {"refund": {"entity": {"id": "rfnd_001", "payment_id": "pay_ok_1", "amount": 150000}}},
    }).encode("utf-8")
    r_ref = client.post("/api/v1/webhooks/razorpay", content=ref_body, headers={"X-Razorpay-Signature": sign(ref_body)})
    assert r_ref.json()["status"] == "processed"
    db_session.refresh(payment)
    assert payment.status == PaymentStatus.REFUNDED

    replay_cap = json.dumps({
        "event": "payment.captured",
        "created_at": 9999999999,
        "payload": {"payment": {"entity": {"id": "pay_ok_1", "order_id": "order_wh_001", "amount": 150000}}},
    }).encode("utf-8")
    client.post("/api/v1/webhooks/razorpay", content=replay_cap, headers={"X-Razorpay-Signature": sign(replay_cap)})
    db_session.refresh(payment)
    assert payment.status == PaymentStatus.REFUNDED


def test_razorpay_order_creation_and_expired_coupon_guard(client, db_session):
    owner_headers = {"Authorization": f"Bearer {login_token(client, 'owner@test.gym', 'OwnerPass@123', 'admin')}"}
    plans = client.get("/api/v1/plans").json()
    plan_id = plans[0]["id"]

    # Create coupon valid right now
    now = datetime.now(timezone.utc)
    c_resp = client.post(
        "/api/v1/admin/coupons",
        headers=owner_headers,
        json={
            "code": "FLASH10",
            "name": "Flash 10%",
            "discount_type": "PERCENTAGE",
            "discount_value": 10,
            "start_date": (now - timedelta(hours=1)).isoformat(),
            "end_date": (now + timedelta(days=1)).isoformat(),
        },
    )
    assert c_resp.status_code == 201
    coupon_id = c_resp.json()["id"]

    cust = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Dev", "email": "dev@test.com", "phone": "9444444444", "password": "Password@123"},
    )
    cust_headers = {"Authorization": f"Bearer {cust.json()['access_token']}"}
    reg = client.post("/api/v1/registrations", headers=cust_headers, json={"plan_id": plan_id, "coupon_code": "FLASH10"}).json()

    # Mock Razorpay order API to verify live paise amount (1500 - 10% = 1350 -> 135000 paise)
    mock_resp = MagicMock()
    mock_resp.status_code = 201
    mock_resp.json.return_value = {"id": "order_mock_1350", "amount": 135000, "currency": "INR"}
    with patch("app.services.payment_service.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.return_value = mock_resp
        order_resp = client.post("/api/v1/payments/create-order", headers=cust_headers, json={"registration_id": reg["id"]})
    assert order_resp.status_code == 200
    assert order_resp.json()["amount_paise"] == 135000

    # Deactivate coupon -> new create-order on a registration with that coupon returns 409 (never silently overcharges!)
    reg2 = client.post("/api/v1/registrations", headers=cust_headers, json={"plan_id": plan_id, "coupon_code": "FLASH10"}).json()
    client.put(f"/api/v1/admin/coupons/{coupon_id}", headers=owner_headers, json={"is_active": False})
    conflict = client.post("/api/v1/payments/offline-request", headers=cust_headers, json={"registration_id": reg2["id"], "payment_method": "CASH_AT_GYM"})
    assert conflict.status_code == 409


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
    cust = client.post(
        "/api/v1/auth/register",
        json={"full_name": "=CMD|' /C calc'!A0", "email": "evil@test.com", "phone": "9555555555", "password": "Password@123"},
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
    # Double-confirming must fail (400)
    assert (
        client.post(
            f"/api/v1/admin/payments/{pay['id']}/confirm-offline",
            headers=staff_headers,
            json={"offline_reference": "CASH-999-DUP"},
        ).status_code
        == 400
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
