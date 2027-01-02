"""Additional security regression tests closing pre-deploy audit gaps."""

import logging
import re
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import utcnow
from app.models.entities import Membership, MembershipPlan, MembershipRequest, Payment, User
from app.models.enums import (
    MembershipRequestStatus,
    MembershipStatus,
    PaymentConfirmationStatus,
    PaymentMethod,
    PaymentStatus,
)
from tests.conftest import login_token, register_and_verify


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_cross_member_receipt_and_screenshot_blocked(client, db_session):
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))
    alice_tok = register_and_verify(
        client,
        {"full_name": "Alice One", "email": "alice.sec@example.com", "phone": "9812340001", "password": "StrongPass@123"},
    ).json()["access_token"]
    bob_tok = register_and_verify(
        client,
        {"full_name": "Bob Two", "email": "bob.sec@example.com", "phone": "9812340002", "password": "StrongPass@123"},
    ).json()["access_token"]

    alice = db_session.scalar(select(User).where(User.email == "alice.sec@example.com"))

    with patch("app.services.notification_service.send_email_sync", return_value=False):
        r_req = client.post("/api/v1/membership-requests", json={"plan_id": str(plan.id)}, headers=_auth(alice_tok))
    assert r_req.status_code == 201
    req_id = r_req.json()["id"]

    mreq = db_session.get(MembershipRequest, __import__("uuid").UUID(req_id))
    mreq.status = MembershipRequestStatus.QR_SENT
    db_session.commit()

    # Alice uploads a valid PNG proof screenshot
    from io import BytesIO
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (32, 32), (240, 240, 240)).save(buf, format="PNG")
    png_bytes = buf.getvalue()
    up = client.post(
        f"/api/v1/membership-requests/{req_id}/submit-proof",
        headers=_auth(alice_tok),
        data={"payment_reference": "UTR9988776655"},
        files={"screenshot": ("proof.png", png_bytes, "image/png")},
    )
    assert up.status_code == 200, up.text

    # Create a payment record for Alice
    pay = Payment(
        receipt_number="RCP-SEC-ALICE",
        membership_request_id=mreq.id,
        user_id=alice.id,
        amount=Decimal("1500.00"),
        currency="INR",
        payment_method=PaymentMethod.UPI_QR,
        status=PaymentStatus.SUCCESS,
        confirmation_status=PaymentConfirmationStatus.CONFIRMED,
        offline_reference="UTR9988776655",
        paid_at=utcnow(),
    )
    db_session.add(pay)
    db_session.commit()

    # Unauthenticated screenshot & receipt access blocked
    assert client.get(f"/api/v1/membership-requests/{req_id}/screenshot").status_code == 401
    assert client.get(f"/api/v1/payments/{pay.id}/receipt.pdf").status_code == 401

    # Bob cannot access Alice's request, screenshot, payment, or receipt PDF
    assert client.get(f"/api/v1/membership-requests/{req_id}", headers=_auth(bob_tok)).status_code == 403
    assert client.get(f"/api/v1/membership-requests/{req_id}/screenshot", headers=_auth(bob_tok)).status_code == 403
    assert client.get(f"/api/v1/payments/{pay.id}", headers=_auth(bob_tok)).status_code == 403
    assert client.get(f"/api/v1/payments/{pay.id}/receipt.pdf", headers=_auth(bob_tok)).status_code == 403

    # Alice CAN access her own screenshot & receipt PDF
    assert client.get(f"/api/v1/membership-requests/{req_id}/screenshot", headers=_auth(alice_tok)).status_code == 200
    assert client.get(f"/api/v1/payments/{pay.id}/receipt.pdf", headers=_auth(alice_tok)).status_code == 200

    # Clean up uploaded proof file from disk
    from app.core.uploads import delete_stored_image
    db_session.refresh(mreq)
    delete_stored_image(mreq.screenshot_path)


def test_screenshot_upload_rejects_bad_type_and_oversize(client, db_session):
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))
    tok = register_and_verify(
        client,
        {"full_name": "Upload Tester", "email": "upload.sec@example.com", "phone": "9812340003", "password": "StrongPass@123"},
    ).json()["access_token"]

    with patch("app.services.notification_service.send_email_sync", return_value=False):
        r_req = client.post("/api/v1/membership-requests", json={"plan_id": str(plan.id)}, headers=_auth(tok))
    req_id = r_req.json()["id"]
    mreq = db_session.get(MembershipRequest, __import__("uuid").UUID(req_id))
    mreq.status = MembershipRequestStatus.QR_SENT
    db_session.commit()

    # Fake executable disguised as .png
    bad = client.post(
        f"/api/v1/membership-requests/{req_id}/submit-proof",
        headers=_auth(tok),
        files={"screenshot": ("evil.png", b"MZ\x90\x00" + b"X" * 32, "image/png")},
    )
    assert bad.status_code == 400

    # Oversized (> 5 MB)
    huge = b"\x89PNG\r\n\x1a\n" + b"A" * (5 * 1024 * 1024 + 100)
    big = client.post(
        f"/api/v1/membership-requests/{req_id}/submit-proof",
        headers=_auth(tok),
        files={"screenshot": ("huge.png", huge, "image/png")},
    )
    assert big.status_code == 413


def test_verify_qr_exposes_minimal_non_pii_fields(client, db_session):
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))
    reg = register_and_verify(
        client,
        {"full_name": "Rahul Sharma", "email": "rahul.secret@example.com", "phone": "9812349988", "password": "StrongPass@123"},
    )
    tok = reg.json()["access_token"]
    client.put(
        "/api/v1/customers/me",
        headers=_auth(tok),
        json={"address": "42 Private Lane", "emergency_contact_phone": "9900112233"},
    )
    user = db_session.scalar(select(User).where(User.email == "rahul.secret@example.com"))
    now = utcnow()
    db_session.add(
        Membership(
            membership_number="MDF-MIN-001",
            qr_code_token="tok-minimal-pii-check",
            user_id=user.id,
            plan_id=plan.id,
            plan_name_snapshot=plan.name,
            duration_days_snapshot=30,
            original_price_snapshot=Decimal("1500.00"),
            discount_snapshot=Decimal("0.00"),
            price_paid=Decimal("1500.00"),
            start_date=now - timedelta(days=1),
            end_date=now + timedelta(days=29),
            status=MembershipStatus.ACTIVE,
        )
    )
    db_session.commit()

    r = client.get("/api/v1/memberships/verify/tok-minimal-pii-check")
    assert r.status_code == 200
    body = r.json()
    raw = r.text
    assert body["valid"] is True
    assert body["member_display_name"] == "Rahul S."
    # Ensure no sensitive PII fields or values leak
    for forbidden in ("email", "phone", "address", "emergency", "date_of_birth", "password", "rahul.secret@example.com", "9812349988", "42 Private Lane", "9900112233"):
        assert forbidden not in raw


def test_logs_never_leak_passwords_otps_or_tokens(client, caplog, monkeypatch):
    monkeypatch.setenv("OTP_DEV_LOG_ONLY", "false")
    get_settings.cache_clear()
    try:
        caplog.set_level(logging.DEBUG)
        sent_emails: list[str] = []

        def _cap(_to, _subj, body, *, html_body=None):
            sent_emails.append(body)
            return True

        secret_pw = "UltraSecretPass!#9876"
        with patch("app.services.otp_service.send_email_sync", side_effect=_cap), \
             patch("app.api.v1.auth.send_email_sync", side_effect=_cap):
            r_reg = client.post(
                "/api/v1/auth/register",
                json={"full_name": "Log Safe", "email": "logsafe@example.com", "phone": "9812345566", "password": secret_pw},
            )
            assert r_reg.status_code == 201
            m = re.search(r"\b(\d{6})\b", sent_emails[-1])
            otp_code = m.group(1)
            r_ver = client.post("/api/v1/auth/verify-email", json={"email": "logsafe@example.com", "code": otp_code})
            assert r_ver.status_code == 200

            r_login = client.post("/api/v1/auth/login", json={"identifier": "logsafe@example.com", "password": secret_pw})
            assert r_login.status_code == 200
            access_tok = r_login.json()["access_token"]

            r_reset = client.post("/api/v1/auth/password-reset/request", json={"email": "logsafe@example.com"})
            assert r_reset.status_code == 200
            tm = re.search(r"token=([A-Za-z0-9_\-]+)", sent_emails[-1])
            reset_tok = tm.group(1)

        all_logs = caplog.text
        assert secret_pw not in all_logs
        assert otp_code not in all_logs
        assert access_tok not in all_logs
        assert reset_tok not in all_logs
    finally:
        get_settings.cache_clear()
