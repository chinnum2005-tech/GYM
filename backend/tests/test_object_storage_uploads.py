"""Tests for Neon Object Storage encrypted uploads, compression, and 90-day retention."""

from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.security import utcnow
from app.core.uploads import (
    PROOF_TARGET_BYTES,
    cleanup_expired_screenshots,
    decrypt_image_bytes,
    encrypt_image_bytes,
    read_stored_image,
    save_validated_image,
)
from app.models.entities import AuditLog, MembershipPlan, MembershipRequest, Payment, User
from app.models.enums import (
    MembershipRequestStatus,
    PaymentConfirmationStatus,
    PaymentMethod,
    PaymentStatus,
)
from tests.conftest import register_and_verify


def _make_screenshot_png(width: int = 1600, height: int = 2400) -> bytes:
    """Create a realistic high-res screenshot PNG with dark text/UTR and colorful regions."""
    import random

    rng = random.Random(42)
    img = Image.new("RGB", (width, height), (245, 247, 250))
    draw = ImageDraw.Draw(img)
    # Noisy gradient/card header to make raw PNG large
    for y in range(0, 500, 4):
        c = (rng.randint(20, 120), rng.randint(40, 180), rng.randint(80, 220))
        draw.rectangle([0, y, width, y + 4], fill=c)
    # Crisp UTR text block
    draw.rectangle([80, 600, width - 80, 900], fill=(255, 255, 255), outline=(20, 20, 20), width=4)
    draw.text((140, 700), "UTR: 436512345678  PAID Rs. 1500.00", fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_qr_png(size: int = 600) -> bytes:
    img = Image.new("RGB", (size, size), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    step = size // 12
    for r in range(12):
        for c in range(12):
            if (r * 7 + c * 3) % 2 == 0:
                draw.rectangle([c * step, r * step, (c + 1) * step, (r + 1) * step], fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _fake_s3_store():
    store: dict[str, bytes] = {}
    client = MagicMock()

    def put_object(Bucket, Key, Body, ContentType=None):
        assert ContentType == "application/octet-stream"
        store[Key] = Body

    def get_object(Bucket, Key):
        if Key not in store:
            err = Exception("NotFound")
            err.response = {"Error": {"Code": "NoSuchKey"}}
            raise err
        body = MagicMock()
        body.read.return_value = store[Key]
        return {"Body": body}

    def delete_object(Bucket, Key):
        store.pop(Key, None)

    client.put_object.side_effect = put_object
    client.get_object.side_effect = get_object
    client.delete_object.side_effect = delete_object
    return client, store


def _prod_base_kwargs() -> dict:
    return dict(
        ENVIRONMENT="production",
        SECRET_KEY="s" * 64,
        OTP_DEV_LOG_ONLY=False,
        COOKIE_SECURE=True,
        DEBUG=False,
        DATABASE_URL="postgresql+psycopg2://u:p@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        DISTRIBUTED_RATE_LIMITING=True,
        ENFORCE_OWNER_2FA=True,
        SEED_OWNER_PASSWORD="VeryStrongOwnerPassword!99",
        SEED_STAFF_PASSWORD="VeryStrongStaffPassword!99",
        FILE_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        AWS_ENDPOINT_URL_S3="https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech",
        AWS_REGION="ap-southeast-1",
        AWS_ACCESS_KEY_ID="nak_live_test_key",
        AWS_SECRET_ACCESS_KEY="test-secret-access-key",
        NEON_BUCKET_NAME="md-fitness-private",
    )


def test_production_requires_separate_file_encryption_key_and_storage_env():
    # Valid config passes
    Settings(**_prod_base_kwargs())

    # Missing FILE_ENCRYPTION_KEY fails (NO fallback to SECRET_KEY)
    kw = _prod_base_kwargs()
    kw["FILE_ENCRYPTION_KEY"] = ""
    with pytest.raises(ValueError, match="FILE_ENCRYPTION_KEY"):
        Settings(**kw)

    # FILE_ENCRYPTION_KEY equal to SECRET_KEY fails
    kw = _prod_base_kwargs()
    kw["FILE_ENCRYPTION_KEY"] = kw["SECRET_KEY"]
    with pytest.raises(ValueError, match="separate"):
        Settings(**kw)

    # Missing Neon Object Storage variable fails
    kw = _prod_base_kwargs()
    kw["NEON_BUCKET_NAME"] = ""
    with pytest.raises(ValueError, match="NEON_BUCKET_NAME"):
        Settings(**kw)


def test_encrypted_upload_compresses_proof_and_keeps_qr_lossless(monkeypatch):
    import asyncio
    from starlette.datastructures import UploadFile

    fkey = Fernet.generate_key().decode()
    monkeypatch.setenv("FILE_ENCRYPTION_KEY", fkey)
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech")
    monkeypatch.setenv("AWS_REGION", "ap-southeast-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "nak_live_dummy")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "dummy-secret")
    monkeypatch.setenv("NEON_BUCKET_NAME", "md-fitness-private")
    get_settings.cache_clear()

    s3_client, store = _fake_s3_store()
    try:
        with patch("app.core.uploads._get_s3_client", return_value=s3_client):
            # 1. Payment screenshot -> compressed WebP (~150 KB target), encrypted at rest
            shot_raw = _make_screenshot_png()
            shot_up = UploadFile(filename="shot.png", file=BytesIO(shot_raw))
            shot_key, shot_mime = asyncio.run(save_validated_image(shot_up, "proofs"))
            assert shot_key.startswith("proofs/") and shot_key.endswith(".webp.enc")
            assert shot_mime == "image/webp"
            # Raw stored object MUST be ciphertext, NOT a readable image
            assert not store[shot_key].startswith(b"RIFF")
            assert not store[shot_key].startswith(b"\x89PNG")
            # Decrypted read returns valid WebP under target size
            dec_shot, dec_mime = read_stored_image(shot_key)
            assert dec_mime == "image/webp"
            assert len(dec_shot) <= PROOF_TARGET_BYTES

            # 2. Owner UPI QR -> lossless sharp PNG, encrypted at rest
            qr_raw = _make_qr_png()
            qr_up = UploadFile(filename="upi.png", file=BytesIO(qr_raw))
            qr_key, qr_mime = asyncio.run(save_validated_image(qr_up, "qr"))
            assert qr_key.startswith("qr/") and qr_key.endswith(".png.enc")
            assert qr_mime == "image/png"
            assert not store[qr_key].startswith(b"\x89PNG")
            dec_qr, dec_qr_mime = read_stored_image(qr_key)
            assert dec_qr_mime == "image/png"
            with Image.open(BytesIO(dec_qr)) as qr_img:
                assert qr_img.size == (600, 600)

            # 3. Wrong FILE_ENCRYPTION_KEY fails cleanly (never returns raw ciphertext)
            monkeypatch.setenv("FILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
            get_settings.cache_clear()
            with pytest.raises(Exception):
                read_stored_image(shot_key)
    finally:
        get_settings.cache_clear()


def test_decrypt_fails_without_file_encryption_key(monkeypatch):
    fkey = Fernet.generate_key().decode()
    monkeypatch.setenv("FILE_ENCRYPTION_KEY", fkey)
    get_settings.cache_clear()
    try:
        ct = encrypt_image_bytes(b"secret-image-bytes")
        assert decrypt_image_bytes(ct) == b"secret-image-bytes"

        # Unsetting FILE_ENCRYPTION_KEY must fail rather than falling back to SECRET_KEY
        monkeypatch.setenv("FILE_ENCRYPTION_KEY", "")
        get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="FILE_ENCRYPTION_KEY"):
            encrypt_image_bytes(b"secret-image-bytes")
        with pytest.raises(RuntimeError, match="FILE_ENCRYPTION_KEY"):
            decrypt_image_bytes(ct)
    finally:
        get_settings.cache_clear()


def test_retention_cleanup_deletes_only_old_reviewed_screenshots_and_keeps_payments(client, db_session, monkeypatch):
    fkey = Fernet.generate_key().decode()
    monkeypatch.setenv("FILE_ENCRYPTION_KEY", fkey)
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "nak_live_dummy")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "dummy-secret")
    monkeypatch.setenv("NEON_BUCKET_NAME", "md-fitness-private")
    get_settings.cache_clear()

    reg = register_and_verify(
        client,
        {"full_name": "Retention User", "email": "ret@example.com", "phone": "9812348877", "password": "StrongPass@123"},
    )
    user = db_session.scalar(select(User).where(User.email == "ret@example.com"))
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))
    now = utcnow()

    s3_client, store = _fake_s3_store()
    old_key = "proofs/old_approved.webp.enc"
    recent_key = "proofs/recent_approved.webp.enc"
    open_key = "proofs/open_review.webp.enc"
    store[old_key] = b"old-enc"
    store[recent_key] = b"recent-enc"
    store[open_key] = b"open-enc"

    old_req = MembershipRequest(
        request_number="MDF-RET-OLD",
        customer_id=user.id,
        plan_id=plan.id,
        plan_name_snapshot=plan.name,
        duration_days_snapshot=30,
        plan_price_snapshot=Decimal("1500.00"),
        discount_snapshot=Decimal("0.00"),
        tax_rate_snapshot=Decimal("0.00"),
        tax_amount_snapshot=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=MembershipRequestStatus.APPROVED,
        screenshot_path=old_key,
        screenshot_mime="image/webp",
        payment_reference="UTR-OLD-KEEP-ME",
        approved_at=now - timedelta(days=95),
    )
    recent_req = MembershipRequest(
        request_number="MDF-RET-NEW",
        customer_id=user.id,
        plan_id=plan.id,
        plan_name_snapshot=plan.name,
        duration_days_snapshot=30,
        plan_price_snapshot=Decimal("1500.00"),
        discount_snapshot=Decimal("0.00"),
        tax_rate_snapshot=Decimal("0.00"),
        tax_amount_snapshot=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=MembershipRequestStatus.APPROVED,
        screenshot_path=recent_key,
        screenshot_mime="image/webp",
        payment_reference="UTR-RECENT",
        approved_at=now - timedelta(days=30),
    )
    open_req = MembershipRequest(
        request_number="MDF-RET-OPEN",
        customer_id=user.id,
        plan_id=plan.id,
        plan_name_snapshot=plan.name,
        duration_days_snapshot=30,
        plan_price_snapshot=Decimal("1500.00"),
        discount_snapshot=Decimal("0.00"),
        tax_rate_snapshot=Decimal("0.00"),
        tax_amount_snapshot=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=MembershipRequestStatus.UNDER_REVIEW,
        screenshot_path=open_key,
        screenshot_mime="image/webp",
        payment_reference="UTR-OPEN",
        updated_at=now - timedelta(days=120),
    )
    db_session.add_all([old_req, recent_req, open_req])
    db_session.flush()
    db_session.add(
        Payment(
            receipt_number="RCP-RET-001",
            membership_request_id=old_req.id,
            user_id=user.id,
            amount=Decimal("1500.00"),
            currency="INR",
            payment_method=PaymentMethod.UPI_QR,
            status=PaymentStatus.SUCCESS,
            confirmation_status=PaymentConfirmationStatus.CONFIRMED,
            offline_reference="UTR-OLD-KEEP-ME",
            paid_at=now - timedelta(days=95),
        )
    )
    db_session.commit()

    try:
        with patch("app.core.uploads._get_s3_client", return_value=s3_client):
            purged = cleanup_expired_screenshots(db_session, retention_days=90)
        assert purged == 1
        assert old_key not in store
        assert recent_key in store
        assert open_key in store

        db_session.expire_all()
        assert db_session.get(MembershipRequest, old_req.id).screenshot_path is None
        assert db_session.get(MembershipRequest, old_req.id).payment_reference == "UTR-OLD-KEEP-ME"
        assert db_session.get(MembershipRequest, recent_req.id).screenshot_path == recent_key
        assert db_session.get(MembershipRequest, open_req.id).screenshot_path == open_key

        # Payment record kept intact
        kept_pay = db_session.scalar(select(Payment).where(Payment.receipt_number == "RCP-RET-001"))
        assert kept_pay is not None
        assert kept_pay.offline_reference == "UTR-OLD-KEEP-ME"

        # Audit log written
        audit = db_session.scalar(select(AuditLog).where(AuditLog.action == "SCREENSHOT_RETENTION_PURGED"))
        assert audit is not None
    finally:
        get_settings.cache_clear()
