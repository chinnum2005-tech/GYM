"""Comprehensive automated security regression suite for Apex Iron Gym."""

import base64
import hashlib
import hmac
import json
import logging
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from jose import jwt
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import ALGORITHM, create_access_token, hash_token, utcnow
from app.core.totp import generate_totp_code
from app.models.entities import (
    AuditLog,
    ContactChangeRequest,
    MembershipPlan,
    OtpCode,
    PasswordResetToken,
    RefreshToken,
    StaffInvitation,
    User,
)
from app.models.enums import OtpPurpose, StaffInvitationStatus, UserRole
from app.services.otp_service import issue_otp
from tests.conftest import login_token, register_and_verify


def _register_customer(client, name: str, email: str, phone: str, password: str = "StrongPass@123"):
    return register_and_verify(
        client,
        {"full_name": name, "email": email, "phone": phone, "password": password},
    ).json()


# ---------------------------------------------------------------------------
# PART 1: Login, Brute-Force Lockout, Enumeration & OTP Security
# ---------------------------------------------------------------------------
def test_login_brute_force_temporary_lockout_and_audit(client, db_session):
    _register_customer(client, "Victim User", "victim@test.com", "9800000001")
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login",
            json={"identifier": "victim@test.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401
        assert r.json()["detail"] == "Invalid email/mobile or password."

    # 6th attempt even with CORRECT password must be temporarily locked (429)
    locked = client.post(
        "/api/v1/auth/login",
        json={"identifier": "victim@test.com", "password": "StrongPass@123"},
    )
    assert locked.status_code == 429
    assert "temporarily locked" in locked.json()["detail"].lower()

    # Unknown account returns identical generic 401 message (no enumeration)
    unknown = client.post(
        "/api/v1/auth/login",
        json={"identifier": "nonexistent@test.com", "password": "WrongPassword!"},
    )
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == "Invalid email/mobile or password."

    # Audit log captured ACCOUNT_LOCKED and LOGIN_FAILED without plaintext password
    logs = db_session.scalars(select(AuditLog)).all()
    actions = {l.action for l in logs}
    assert "ACCOUNT_LOCKED" in actions
    assert "LOGIN_FAILED" in actions
    for l in logs:
        assert "WrongPassword!" not in json.dumps(l.new_value or {})
        assert "StrongPass@123" not in json.dumps(l.new_value or {})


def test_otp_cooldown_expiry_reuse_replacement_and_no_leak(client, db_session, caplog):
    caplog.set_level(logging.INFO)
    _register_customer(client, "Otp User", "otpuser@test.com", "9811111111")

    # 1. Send OTP in non-dev (testing) environment — no dev_otp_hint, no OTP value in logs
    r1 = client.post(
        "/api/v1/auth/send-otp",
        json={"target": "9811111111", "purpose": "PASSWORD_RESET"},
    )
    assert r1.status_code == 200
    assert r1.json()["dev_otp_hint"] is None
    assert "Code=" not in caplog.text

    # 2. Enumeration-safe identical response for non-existent account
    r_unknown = client.post(
        "/api/v1/auth/send-otp",
        json={"target": "9999999999", "purpose": "PASSWORD_RESET"},
    )
    assert r_unknown.status_code == 200
    assert r_unknown.json()["message"] == r1.json()["message"]

    # 3. Immediate resend triggers cooldown (429)
    r_cool = client.post(
        "/api/v1/auth/send-otp",
        json={"target": "9811111111", "purpose": "PASSWORD_RESET"},
    )
    assert r_cool.status_code == 429

    # 4. Replaced OTP becomes invalid
    otp_row = db_session.scalar(select(OtpCode).where(OtpCode.target == "9811111111"))
    assert otp_row is not None
    # Age created_at to pass cooldown and verify replacement invalidates old OTP
    otp_row.created_at = utcnow() - timedelta(seconds=120)
    db_session.commit()
    old_id = otp_row.id

    r2 = client.post(
        "/api/v1/auth/send-otp",
        json={"target": "9811111111", "purpose": "PASSWORD_RESET"},
    )
    assert r2.status_code == 200
    old_refreshed = db_session.get(OtpCode, old_id)
    assert old_refreshed.consumed_at is not None

    # 5. Expired OTP fails verification
    latest_otp = db_session.scalar(
        select(OtpCode)
        .where(OtpCode.target == "9811111111", OtpCode.consumed_at.is_(None))
        .order_by(OtpCode.created_at.desc())
    )
    latest_otp.expires_at = utcnow() - timedelta(seconds=5)
    db_session.commit()
    exp_resp = client.post(
        "/api/v1/auth/verify-otp",
        json={"target": "9811111111", "purpose": "PASSWORD_RESET", "code": "123456"},
    )
    assert exp_resp.status_code == 400

    # 6. Brute-force OTP verification triggers temporary 429 block
    rate_limiter.reset()
    otp_new, _ = issue_otp(db_session, "9822222222", OtpPurpose.PASSWORD_RESET)
    otp_new.created_at = utcnow() - timedelta(seconds=120)
    db_session.commit()
    for i in range(4):
        bad = client.post(
            "/api/v1/auth/verify-otp",
            json={"target": "9822222222", "purpose": "PASSWORD_RESET", "code": "000000"},
        )
        assert bad.status_code == 400
    fifth = client.post(
        "/api/v1/auth/verify-otp",
        json={"target": "9822222222", "purpose": "PASSWORD_RESET", "code": "000000"},
    )
    assert fifth.status_code == 429


# ---------------------------------------------------------------------------
# PART 2: JWT Signature, Claims, Refresh Reuse Detection & Session Revocation
# ---------------------------------------------------------------------------
def test_jwt_validation_missing_tampered_alg_none_iss_aud_expired(client, db_session):
    reg = _register_customer(client, "Jwt User", "jwt@test.com", "9833333333")
    uid = reg["user"]["id"]
    cfg = get_settings()

    # Missing JWT -> 401
    assert client.get("/api/v1/auth/me").status_code == 401

    # Invalid / malformed JWT -> 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401

    # Tampered signature -> 401
    good_tok = reg["access_token"]
    parts = good_tok.split(".")
    tampered = f"{parts[0]}.{parts[1]}.{'A' * len(parts[2])}"
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    # alg=none attack -> 401
    h = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    p = base64.urlsafe_b64encode(
        json.dumps({"sub": uid, "role": "OWNER", "type": "access", "tv": 0, "iss": cfg.JWT_ISSUER, "aud": cfg.JWT_AUDIENCE, "iat": 1, "exp": 9999999999}).encode()
    ).rstrip(b"=").decode()
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {h}.{p}."}).status_code == 401

    # Wrong issuer -> 401
    now = int(utcnow().timestamp())
    wrong_iss = jwt.encode(
        {"sub": uid, "role": "CUSTOMER", "type": "access", "tv": 0, "iss": "evil-api", "aud": cfg.JWT_AUDIENCE, "iat": now, "exp": now + 600},
        cfg.SECRET_KEY,
        algorithm=ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {wrong_iss}"}).status_code == 401

    # Wrong audience -> 401
    wrong_aud = jwt.encode(
        {"sub": uid, "role": "CUSTOMER", "type": "access", "tv": 0, "iss": cfg.JWT_ISSUER, "aud": "evil-client", "iat": now, "exp": now + 600},
        cfg.SECRET_KEY,
        algorithm=ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {wrong_aud}"}).status_code == 401

    # Expired JWT -> 401
    expired = jwt.encode(
        {"sub": uid, "role": "CUSTOMER", "type": "access", "tv": 0, "iss": cfg.JWT_ISSUER, "aud": cfg.JWT_AUDIENCE, "iat": now - 3600, "exp": now - 60},
        cfg.SECRET_KEY,
        algorithm=ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # Valid JWT works -> 200
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {good_tok}"}).status_code == 200


def test_refresh_token_rotation_reuse_detection_and_logout(client, db_session):
    reg = _register_customer(client, "Refresh User", "ref@test.com", "9844444444")
    rt1 = client.cookies.get("refresh_token")

    # Rotate rt1 -> rt2
    r_rot = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
    assert r_rot.status_code == 200
    rt2 = r_rot.cookies.get("refresh_token")
    at2 = r_rot.json()["access_token"]
    assert rt2 != rt1

    # Presenting already-rotated rt1 triggers REUSE DETECTION: revokes rt2 AND bumps token_version!
    reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
    assert reuse.status_code == 401
    assert "reuse" in reuse.json()["detail"].lower()

    # Subsequent use of rt2 MUST fail
    r_rt2 = client.post("/api/v1/auth/refresh", json={"refresh_token": rt2})
    assert r_rt2.status_code == 401

    # Access token at2 is ALSO dead immediately due to token_version bump
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {at2}"}).status_code == 401

    # Logout invalidates server-side session
    login_r = client.post("/api/v1/auth/login", json={"identifier": "ref@test.com", "password": "StrongPass@123"})
    assert login_r.status_code == 200
    rt3 = login_r.cookies.get("refresh_token")
    assert client.post("/api/v1/auth/logout", json={"refresh_token": rt3}).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt3}).status_code == 401


def test_logout_all_and_active_sessions_management(client):
    reg = _register_customer(client, "Sess User", "sess@test.com", "9855555555")
    token = reg["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Open a second session
    login2 = client.post("/api/v1/auth/login", json={"identifier": "sess@test.com", "password": "StrongPass@123"})
    assert login2.status_code == 200

    sessions = client.get("/api/v1/auth/sessions", headers=headers)
    assert sessions.status_code == 200
    assert len(sessions.json()) >= 2

    # Logout all bumps token_version -> immediately invalidates existing access token
    assert client.post("/api/v1/auth/logout-all", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


# ---------------------------------------------------------------------------
# PART 3: CSPRNG Password Reset & Verified Email/Mobile Change
# ---------------------------------------------------------------------------
def test_password_reset_link_single_use_expiry_and_session_invalidation(client, db_session):
    reg = _register_customer(client, "Reset User", "resetme@test.com", "9866666666", "OldPass@123")
    old_access = reg["access_token"]
    old_refresh = client.cookies.get("refresh_token")

    # Request reset for unknown email -> identical generic 200 (no enumeration)
    r_unk = client.post("/api/v1/auth/password-reset/request", json={"email": "nobody@test.com"})
    r_real = client.post("/api/v1/auth/password-reset/request", json={"email": "resetme@test.com"})
    assert r_unk.status_code == 200 and r_real.status_code == 200
    assert r_unk.json()["message"] == r_real.json()["message"]
    assert r_real.json()["dev_reset_token"] is None  # Never exposed in non-dev

    # Extract raw token by capturing email body
    captured = {}

    def _capture_email(_to, _subj, body, **_kwargs):
        captured["body"] = body
        return True

    # Wait around per-email limiter by resetting limiter for test flow
    rate_limiter.reset()
    with patch("app.api.v1.auth.send_email_sync", side_effect=_capture_email):
        r2 = client.post("/api/v1/auth/password-reset/request", json={"email": "resetme@test.com"})
        assert r2.status_code == 200
    raw_token = captured["body"].split("token=")[1].split()[0]

    # Token is stored ONLY as SHA-256 hash
    rec = db_session.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(raw_token)))
    assert rec is not None and rec.token_hash != raw_token

    # Expired token rejected
    rec.expires_at = utcnow() - timedelta(minutes=1)
    db_session.commit()
    assert (
        client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": raw_token, "new_password": "NewStrongPassword@99"},
        ).status_code
        == 400
    )

    # Restore expiry & confirm reset
    rec.expires_at = utcnow() + timedelta(minutes=10)
    db_session.commit()
    ok = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "NewStrongPassword@99"},
    )
    assert ok.status_code == 200

    # Reused token rejected
    reused = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "AnotherPassword@99"},
    )
    assert reused.status_code == 400

    # Old access token AND old refresh token are immediately invalidated
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_access}"}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401

    # New password works
    new_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "resetme@test.com", "password": "NewStrongPassword@99"},
    )
    assert new_login.status_code == 200


def test_verified_contact_change_requires_password_and_code(client, db_session):
    reg = _register_customer(client, "Contact User", "oldemail@test.com", "9877777777", "MyPass@123")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    # Wrong password rejected
    bad_pw = client.post(
        "/api/v1/auth/change-contact/request",
        headers=headers,
        json={"contact_type": "email", "new_value": "newemail@test.com", "current_password": "Wrong!"},
    )
    assert bad_pw.status_code == 401

    # Valid password sends code to new email
    captured = {}

    def _cap(to, _subj, body):
        captured[to] = body

    with patch("app.api.v1.auth.send_email_sync", side_effect=_cap):
        req_r = client.post(
            "/api/v1/auth/change-contact/request",
            headers=headers,
            json={"contact_type": "email", "new_value": "newemail@test.com", "current_password": "MyPass@123"},
        )
    assert req_r.status_code == 200
    assert req_r.json()["dev_code_hint"] is None
    req_id = req_r.json()["request_id"]
    code = captured["newemail@test.com"].split("code is ")[1].split(".")[0]

    # Wrong code rejected
    bad_code = client.post(
        "/api/v1/auth/change-contact/confirm",
        headers=headers,
        json={"request_id": req_id, "code": "000000"},
    )
    assert bad_code.status_code == 400

    # Correct code updates email and notifies previous verified email
    notified = {}
    with patch("app.api.v1.auth.send_email_sync", side_effect=lambda to, s, b: notified.setdefault(to, s)):
        conf = client.post(
            "/api/v1/auth/change-contact/confirm",
            headers=headers,
            json={"request_id": req_id, "code": code},
        )
    assert conf.status_code == 200
    assert conf.json()["email"] == "newemail@test.com"
    assert conf.json()["is_email_verified"] is True
    assert "oldemail@test.com" in notified


# ---------------------------------------------------------------------------
# PART 4: Owner Mandatory 2FA, Recovery Codes, Staff Revocation & Invites
# ---------------------------------------------------------------------------
def test_owner_mandatory_2fa_enrollment_verify_and_recovery_reuse(client, db_session, monkeypatch):
    monkeypatch.setenv("ENFORCE_OWNER_2FA", "true")
    get_settings.cache_clear()
    try:
        # 1. Owner login without 2FA returns mandatory enrollment challenge (no access token!)
        login1 = client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner@test.gym", "password": "OwnerPass@123", "portal": "admin"},
        )
        assert login1.status_code == 200
        d1 = login1.json()
        assert d1["requires_2fa"] is True
        assert d1["enrollment_required"] is True
        assert d1["access_token"] is None
        challenge = d1["challenge_token"]

        # 2. Challenge token CANNOT access protected admin APIs
        assert client.get("/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {challenge}"}).status_code == 401

        # 3. Enroll & verify TOTP before enabling
        enr = client.post("/api/v1/auth/2fa/enroll", json={"challenge_token": challenge})
        assert enr.status_code == 200
        secret = enr.json()["secret"]
        assert enr.json()["otpauth_uri"].startswith("otpauth://totp/")

        # Bad TOTP fails
        assert (
            client.post("/api/v1/auth/2fa/enable", json={"challenge_token": challenge, "code": "000000"}).status_code
            == 400
        )

        # Valid TOTP enables 2FA, returns 10 single-use recovery codes + real tokens
        valid_code = generate_totp_code(secret)
        en = client.post("/api/v1/auth/2fa/enable", json={"challenge_token": challenge, "code": valid_code})
        assert en.status_code == 200
        recovery_codes = en.json()["recovery_codes"]
        assert len(recovery_codes) == 10
        owner_access = en.json()["auth"]["access_token"]
        assert owner_access is not None

        # 4. Owner CANNOT disable mandatory 2FA
        dis = client.post(
            "/api/v1/auth/2fa/disable",
            headers={"Authorization": f"Bearer {owner_access}"},
            json={"current_password": "OwnerPass@123", "code": generate_totp_code(secret)},
        )
        assert dis.status_code == 403

        # 5. Subsequent Owner login requires 2FA challenge
        login2 = client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner@test.gym", "password": "OwnerPass@123", "portal": "admin"},
        )
        assert login2.status_code == 200
        assert login2.json()["requires_2fa"] is True
        assert login2.json()["enrollment_required"] is False
        c2 = login2.json()["challenge_token"]

        # 6. Single-use recovery code works ONCE and fails on reuse
        rc = recovery_codes[0]
        v1 = client.post("/api/v1/auth/2fa/verify", json={"challenge_token": c2, "code": rc})
        assert v1.status_code == 200
        assert v1.json()["access_token"] is not None

        login3 = client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner@test.gym", "password": "OwnerPass@123", "portal": "admin"},
        )
        c3 = login3.json()["challenge_token"]
        v_reuse = client.post("/api/v1/auth/2fa/verify", json={"challenge_token": c3, "code": rc})
        assert v_reuse.status_code == 401
    finally:
        monkeypatch.setenv("ENFORCE_OWNER_2FA", "false")
        get_settings.cache_clear()


def test_staff_deactivation_kills_live_access_token_and_blocks_login(client, db_session):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    staff_tok = login_token(client, "staff@test.gym", "StaffPass@123", portal="admin")
    staff_user = db_session.scalar(select(User).where(User.email == "staff@test.gym"))

    # Staff works initially
    assert client.get("/api/v1/admin/customers", headers={"Authorization": f"Bearer {staff_tok}"}).status_code == 200

    # Owner revokes staff sessions -> live access token dies immediately
    rev = client.post(
        f"/api/v1/admin/staff/{staff_user.id}/revoke-sessions",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert rev.status_code == 200
    assert client.get("/api/v1/admin/customers", headers={"Authorization": f"Bearer {staff_tok}"}).status_code == 401

    # Deactivate staff -> login returns generic 401
    deact = client.put(
        f"/api/v1/admin/staff/{staff_user.id}",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"is_active": False},
    )
    assert deact.status_code == 200
    dead_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "staff@test.gym", "password": "StaffPass@123", "portal": "admin"},
    )
    assert dead_login.status_code == 401
    assert dead_login.json()["detail"] == "Invalid email/mobile or password."


def test_staff_invitation_expiry_and_single_use(client, db_session):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    captured = {}
    with patch("app.api.v1.admin.send_email_sync", side_effect=lambda _to, _s, body: captured.setdefault("body", body)):
        inv_resp = client.post(
            "/api/v1/admin/staff/invitations",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={
                "full_name": "Temp Staff",
                "email": "tempstaff@test.gym",
                "phone": "9888888888",
                "designation": "Coach",
                "permission_keys": ["view_dashboard"],
            },
        )
    assert inv_resp.status_code == 201, inv_resp.text
    assert inv_resp.json()["dev_invite_url"] is None  # Suppressed outside development
    raw_token = captured["body"].split("token=")[1].split()[0]

    # Expire it and confirm rejection
    inv = db_session.scalar(select(StaffInvitation).where(StaffInvitation.email == "tempstaff@test.gym"))
    inv.expires_at = utcnow() - timedelta(minutes=5)
    db_session.commit()
    assert client.get(f"/api/v1/auth/invitations/verify?token={raw_token}").status_code == 400

    # Restore expiry & accept once
    inv.status = StaffInvitationStatus.PENDING
    inv.expires_at = utcnow() + timedelta(hours=24)
    db_session.commit()
    acc1 = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw_token, "password": "StaffAccept@123", "phone": "9888888888"},
    )
    assert acc1.status_code == 201

    # Reusing the invitation token MUST fail
    acc2 = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw_token, "password": "StaffAccept@456", "phone": "9888888889"},
    )
    assert acc2.status_code == 400


def test_customer_cannot_escalate_role_or_access_other_customer_data(client, db_session):
    c1 = _register_customer(client, "Alice", "alice2@test.com", "9711111111")
    c2 = _register_customer(client, "Bob", "bob2@test.com", "9722222222")
    t1 = {"Authorization": f"Bearer {c1['access_token']}"}
    t2 = {"Authorization": f"Bearer {c2['access_token']}"}

    # Customer cannot update their own role via profile endpoint
    r_esc = client.put("/api/v1/customers/me", headers=t1, json={"role": "OWNER", "full_name": "Alice"})
    assert r_esc.status_code == 200
    assert client.get("/api/v1/auth/me", headers=t1).json()["role"] == "CUSTOMER"

    # Customer cannot access admin APIs
    assert client.get("/api/v1/admin/dashboard", headers=t1).status_code == 403
    assert client.get("/api/v1/admin/staff", headers=t1).status_code == 403

    # IDOR: Alice submits a membership request; Bob cannot read it
    plan = db_session.scalar(select(MembershipPlan))
    req_r = client.post("/api/v1/membership-requests", headers=t1, json={"plan_id": str(plan.id)})
    assert req_r.status_code == 201
    req_id = req_r.json()["id"]
    assert client.get(f"/api/v1/membership-requests/{req_id}", headers=t2).status_code in (403, 404)


def test_production_config_requires_owner_2fa_and_jwt_claims():
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 64,
            OTP_DEV_LOG_ONLY=False,
            COOKIE_SECURE=True,
            DEBUG=False,
            DATABASE_URL="postgresql://u:p@host:5432/db",
            CORS_ORIGINS=["https://app.example.com"],
            ENFORCE_OWNER_2FA=False,
        )


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.status_code == 200
    h = r.headers
    assert h.get("x-content-type-options") == "nosniff"
    assert h.get("x-frame-options") == "DENY"
    assert "strict-origin-when-cross-origin" in h.get("referrer-policy", "")
    assert "content-security-policy" in h
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h.get("x-permitted-cross-domain-policies") == "none"
    assert h.get("cross-origin-opener-policy") == "same-origin-allow-popups"
