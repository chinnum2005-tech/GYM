"""Comprehensive tests for Brevo SMTP, password reset by email link, and signup email OTP."""

import hashlib
import re
from datetime import timedelta
from unittest.mock import MagicMock, patch

from sqlalchemy import select

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import hash_token, utcnow
from app.models.entities import OtpCode, PasswordResetToken, User
from app.models.enums import OtpPurpose
from app.services.notification_service import send_email_sync


def _configure_brevo_env(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp-relay.brevo.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "brevo-login@smtp-brevo.com")
    monkeypatch.setenv("SMTP_KEY", "fake-brevo-smtp-key-for-tests")
    monkeypatch.setenv("SENDER_EMAIL", "noreply@mdfitness.in")
    monkeypatch.setenv("APP_URL", "https://mdfitness.in")
    monkeypatch.setenv("OTP_HMAC_SECRET", "dedicated-otp-hmac-secret-for-tests-64-chars-long-0123456789")
    monkeypatch.setenv("OTP_EXPIRE_MINUTES", "10")
    monkeypatch.setenv("PASSWORD_RESET_EXPIRE_MINUTES", "30")
    monkeypatch.setenv("OTP_DEV_LOG_ONLY", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()


def _make_mock_smtp():
    instance = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = instance
    cm.__exit__.return_value = False
    return cm, instance


def _register_and_capture_otp(client, monkeypatch, email: str, phone: str, password: str = "StrongPass@123"):
    _configure_brevo_env(monkeypatch)
    sent_messages = []

    def fake_send_email(to_email, subject, body, *, html_body=None):
        sent_messages.append({"to": to_email, "subject": subject, "body": body, "html": html_body})
        return True

    with patch("app.services.otp_service.send_email_sync", side_effect=fake_send_email):
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Test Member",
                "email": email,
                "phone": phone,
                "password": password,
            },
        )
    code = None
    if sent_messages:
        m = re.search(r"\b(\d{6})\b", sent_messages[-1]["body"])
        code = m.group(1) if m else None
    return resp, code, sent_messages


def test_brevo_smtp_env_vars_and_starttls(monkeypatch):
    _configure_brevo_env(monkeypatch)
    try:
        cm, server = _make_mock_smtp()
        with patch("smtplib.SMTP", return_value=cm) as mock_smtp:
            ok = send_email_sync("member@example.com", "Hello", "Test body", html_body="<p>Test</p>")

        assert ok is True
        mock_smtp.assert_called_once_with("smtp-relay.brevo.com", 587, timeout=15)
        server.starttls.assert_called_once()
        server.login.assert_called_once_with("brevo-login@smtp-brevo.com", "fake-brevo-smtp-key-for-tests")
        server.send_message.assert_called_once()
        sent_msg = server.send_message.call_args[0][0]
        assert "noreply@mdfitness.in" in sent_msg["From"]
        assert sent_msg["To"] == "member@example.com"
    finally:
        get_settings.cache_clear()


def test_signup_email_otp_full_lifecycle_and_hmac(client, db_session, monkeypatch):
    rate_limiter.reset()
    try:
        resp, code, msgs = _register_and_capture_otp(client, monkeypatch, "newuser@mdfitness.example.com", "9811000001")
        assert resp.status_code == 201
        data = resp.json()
        assert data["requires_email_verification"] is True
        assert data["access_token"] is None
        assert data["dev_otp_hint"] is None  # hidden when SMTP succeeds
        assert data["verification_expires_in_seconds"] == 600  # 10 minutes
        assert code is not None and len(code) == 6
        assert msgs[0]["to"] == "newuser@mdfitness.example.com"

        # DB stores only keyed HMAC hash, never raw OTP or plain SHA-256
        otp_row = db_session.scalar(
            select(OtpCode).where(OtpCode.target == "newuser@mdfitness.example.com", OtpCode.purpose == OtpPurpose.VERIFY_EMAIL)
        )
        assert otp_row is not None
        assert otp_row.code_hash != code
        assert otp_row.code_hash != hash_token(f"newuser@mdfitness.example.com:VERIFY_EMAIL:{code}")

        # Unverified user cannot log in (403 after correct password; 401 on wrong password)
        wrong_pw = client.post(
            "/api/v1/auth/login",
            json={"identifier": "newuser@mdfitness.example.com", "password": "WrongPassword!"},
        )
        assert wrong_pw.status_code == 401
        blocked = client.post(
            "/api/v1/auth/login",
            json={"identifier": "newuser@mdfitness.example.com", "password": "StrongPass@123"},
        )
        assert blocked.status_code == 403
        assert "verify your email" in blocked.json()["detail"].lower()

        # Verify with valid OTP -> marks verified, returns success message (no auto-login tokens)
        verify_ok = client.post(
            "/api/v1/auth/verify-email",
            json={"email": "newuser@mdfitness.example.com", "code": code},
        )
        assert verify_ok.status_code == 200
        assert "access_token" not in verify_ok.json()
        assert "sign in" in verify_ok.json()["message"].lower()

        # Reusing the same OTP must fail
        reused = client.post(
            "/api/v1/auth/verify-email",
            json={"email": "newuser@mdfitness.example.com", "code": code},
        )
        assert reused.status_code == 400

        # Login now succeeds and shows verified
        login_ok = client.post(
            "/api/v1/auth/login",
            json={"identifier": "newuser@mdfitness.example.com", "password": "StrongPass@123"},
        )
        assert login_ok.status_code == 200
        assert login_ok.json()["user"]["is_email_verified"] is True
    finally:
        get_settings.cache_clear()


def test_email_otp_wrong_attempts_lockout_and_expired_code(client, db_session, monkeypatch):
    rate_limiter.reset()
    try:
        resp, code, _ = _register_and_capture_otp(client, monkeypatch, "lockout@mdfitness.example.com", "9811000002")
        assert resp.status_code == 201
        wrong_code = "000000" if code != "000000" else "999999"

        # 4 wrong attempts -> 400
        for _ in range(4):
            r = client.post("/api/v1/auth/verify-email", json={"email": "lockout@mdfitness.example.com", "code": wrong_code})
            assert r.status_code == 400

        # 5th wrong attempt -> 429 and code consumed
        r5 = client.post("/api/v1/auth/verify-email", json={"email": "lockout@mdfitness.example.com", "code": wrong_code})
        assert r5.status_code == 429

        # Even the real code must now fail after max attempts exceeded
        r_after = client.post("/api/v1/auth/verify-email", json={"email": "lockout@mdfitness.example.com", "code": code})
        assert r_after.status_code == 429

        # Expired OTP test
        rate_limiter.reset()
        resp2, code2, _ = _register_and_capture_otp(client, monkeypatch, "expired@mdfitness.example.com", "9811000003")
        assert resp2.status_code == 201
        otp_row = db_session.scalar(
            select(OtpCode).where(OtpCode.target == "expired@mdfitness.example.com", OtpCode.purpose == OtpPurpose.VERIFY_EMAIL)
        )
        otp_row.expires_at = utcnow() - timedelta(seconds=5)
        db_session.commit()

        r_exp = client.post("/api/v1/auth/verify-email", json={"email": "expired@mdfitness.example.com", "code": code2})
        assert r_exp.status_code == 400
    finally:
        get_settings.cache_clear()


def test_email_otp_resend_cooldown_and_anti_enumeration(client, db_session, monkeypatch):
    rate_limiter.reset()
    try:
        resp, _, _ = _register_and_capture_otp(client, monkeypatch, "cooldown@mdfitness.example.com", "9811000004")
        assert resp.status_code == 201

        # Immediate resend must hit 60s cooldown
        r_cd = client.post("/api/v1/auth/resend-verification-otp", json={"email": "cooldown@mdfitness.example.com"})
        assert r_cd.status_code == 429

        # Unknown email returns generic 200 without revealing account existence
        r_unknown = client.post("/api/v1/auth/resend-verification-otp", json={"email": "nobody@mdfitness.example.com"})
        assert r_unknown.status_code == 200
        assert r_unknown.json()["dev_otp_hint"] is None
    finally:
        get_settings.cache_clear()


def test_password_reset_email_link_valid_wrong_expired_reused(client, db_session, monkeypatch):
    rate_limiter.reset()
    _configure_brevo_env(monkeypatch)
    try:
        # Register & verify user, then sign in to get an existing session token
        _, code, _ = _register_and_capture_otp(client, monkeypatch, "resetme@mdfitness.example.com", "9811000005")
        v = client.post("/api/v1/auth/verify-email", json={"email": "resetme@mdfitness.example.com", "code": code})
        assert v.status_code == 200
        lr = client.post(
            "/api/v1/auth/login",
            json={"identifier": "resetme@mdfitness.example.com", "password": "StrongPass@123"},
        )
        assert lr.status_code == 200
        old_access_token = lr.json()["access_token"]

        sent_emails = []

        def fake_send(to_email, subject, body, *, html_body=None):
            sent_emails.append({"to": to_email, "subject": subject, "body": body})
            return True

        with patch("app.api.v1.auth.send_email_sync", side_effect=fake_send):
            r_known = client.post("/api/v1/auth/password-reset/request", json={"email": "resetme@mdfitness.example.com"})
            r_unknown = client.post("/api/v1/auth/password-reset/request", json={"email": "doesnotexist@mdfitness.example.com"})

        # Exact same response whether or not email exists
        assert r_known.status_code == 200
        assert r_unknown.status_code == 200
        assert r_known.json()["message"] == r_unknown.json()["message"]
        assert r_known.json()["dev_reset_token"] is None
        assert len(sent_emails) == 1
        assert "https://mdfitness.in/reset-password?token=" in sent_emails[0]["body"]
        assert "30 minutes" in sent_emails[0]["body"]

        raw_token = re.search(r"token=([A-Za-z0-9\-_]+)", sent_emails[0]["body"]).group(1)
        assert len(raw_token) >= 40  # 32 bytes urlsafe base64 = 43 chars

        # Only hash is stored in DB
        rec = db_session.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(raw_token)))
        assert rec is not None
        assert rec.token_hash != raw_token

        # Wrong token rejected
        r_wrong = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": "x" * 43, "new_password": "NewStrongPassword@1"},
        )
        assert r_wrong.status_code == 400

        # Valid token updates password & revokes old sessions
        r_ok = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": raw_token, "new_password": "NewStrongPassword@1"},
        )
        assert r_ok.status_code == 200

        # Old JWT is immediately revoked
        me_old = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_access_token}"})
        assert me_old.status_code == 401

        # Reused token rejected
        r_reused = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": raw_token, "new_password": "AnotherPassword@2"},
        )
        assert r_reused.status_code == 400

        # Expired token rejected
        user = db_session.scalar(select(User).where(User.email == "resetme@mdfitness.example.com"))
        expired_raw = "expired-token-" + "a" * 30
        db_session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(expired_raw),
                expires_at=utcnow() - timedelta(minutes=1),
            )
        )
        db_session.commit()
        r_exp = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": expired_raw, "new_password": "AnotherPassword@3"},
        )
        assert r_exp.status_code == 400

        # Login works with new password, fails with old password
        assert client.post(
            "/api/v1/auth/login",
            json={"identifier": "resetme@mdfitness.example.com", "password": "StrongPass@123"},
        ).status_code == 401
        assert client.post(
            "/api/v1/auth/login",
            json={"identifier": "resetme@mdfitness.example.com", "password": "NewStrongPassword@1"},
        ).status_code == 200
    finally:
        get_settings.cache_clear()


def test_password_reset_rate_limited_by_email(client, monkeypatch):
    rate_limiter.reset()
    _configure_brevo_env(monkeypatch)
    try:
        for _ in range(3):
            r = client.post("/api/v1/auth/password-reset/request", json={"email": "spam@mdfitness.example.com"})
            assert r.status_code == 200
        r4 = client.post("/api/v1/auth/password-reset/request", json={"email": "spam@mdfitness.example.com"})
        assert r4.status_code == 429
    finally:
        get_settings.cache_clear()


def test_admin_owner_can_reset_password_by_email_link(client, monkeypatch):
    rate_limiter.reset()
    _configure_brevo_env(monkeypatch)
    try:
        sent_emails = []

        def fake_send(to_email, subject, body, *, html_body=None):
            sent_emails.append({"to": to_email, "body": body})
            return True

        with patch("app.api.v1.auth.send_email_sync", side_effect=fake_send):
            r = client.post("/api/v1/auth/password-reset/request", json={"email": "owner@test.gym"})
        assert r.status_code == 200
        assert len(sent_emails) == 1
        raw_token = re.search(r"token=([A-Za-z0-9\-_]+)", sent_emails[0]["body"]).group(1)

        ok = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": raw_token, "new_password": "NewOwnerPassword@99"},
        )
        assert ok.status_code == 200

        # Old password rejected, new password works on admin portal
        assert client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner@test.gym", "password": "OwnerPass@123", "portal": "admin"},
        ).status_code == 401
        assert client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner@test.gym", "password": "NewOwnerPassword@99", "portal": "admin"},
        ).status_code == 200
    finally:
        get_settings.cache_clear()
