"""Tests for production SMS OTP gateway dispatch (Fast2SMS, MSG91, Twilio)."""

import logging
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.models.entities import OtpCode
from app.models.enums import OtpPurpose
from app.services.otp_service import _format_phone_numbers, issue_otp, send_sms_otp


def _clear_settings_cache():
    get_settings.cache_clear()


def _mock_response(status_code: int = 200, json_body: dict | None = None):
    req = httpx.Request("POST", "https://example.com/otp?otp=999999")
    resp = httpx.Response(status_code=status_code, json=json_body or {"return": True}, request=req)
    return resp


def test_format_phone_numbers():
    assert _format_phone_numbers("9876543210", "91") == ("9876543210", "919876543210")
    assert _format_phone_numbers("+91 98765-43210", "91") == ("9876543210", "919876543210")
    assert _format_phone_numbers("447911123456", "91") == ("447911123456", "447911123456")


def test_fast2sms_otp_dispatch_success_and_no_dev_hint(monkeypatch, db_session, caplog):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("OTP_DEV_LOG_ONLY", "true")
    monkeypatch.setenv("SMS_PROVIDER", "fast2sms")
    monkeypatch.setenv("SMS_API_KEY", "test-fast2sms-key")
    monkeypatch.setenv("FAST2SMS_ROUTE", "otp")
    _clear_settings_cache()
    try:
        mock_post = MagicMock(return_value=_mock_response(200, {"return": True}))
        with patch("httpx.post", mock_post), caplog.at_level(logging.INFO):
            otp_row, dev_hint = issue_otp(db_session, "9876543210", OtpPurpose.VERIFY_MOBILE)

        assert otp_row is not None
        assert dev_hint is None
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        assert args[0] == "https://www.fast2sms.com/dev/bulkV2"
        assert kwargs["headers"]["authorization"] == "test-fast2sms-key"
        assert kwargs["json"]["route"] == "otp"
        assert kwargs["json"]["numbers"] == "9876543210"
        assert len(kwargs["json"]["variables_values"]) == 6
        assert kwargs["json"]["variables_values"] not in caplog.text
    finally:
        _clear_settings_cache()


def test_fast2sms_payload_rejection_raises_502(monkeypatch):
    monkeypatch.setenv("SMS_PROVIDER", "fast2sms")
    monkeypatch.setenv("SMS_API_KEY", "bad-key")
    _clear_settings_cache()
    try:
        mock_post = MagicMock(return_value=_mock_response(200, {"return": False, "message": "Invalid API key"}))
        with patch("httpx.post", mock_post):
            with pytest.raises(HTTPException) as exc:
                send_sms_otp("9876543210", "123456")
        assert exc.value.status_code == 502
    finally:
        _clear_settings_cache()


def test_msg91_dispatch_success_and_error_redaction(monkeypatch, caplog):
    monkeypatch.setenv("SMS_PROVIDER", "msg91")
    monkeypatch.setenv("SMS_API_KEY", "test-msg91-key")
    monkeypatch.setenv("SMS_TEMPLATE_ID", "tmpl_12345")
    _clear_settings_cache()
    try:
        mock_post = MagicMock(return_value=_mock_response(200, {"type": "success"}))
        with patch("httpx.post", mock_post):
            assert send_sms_otp("9876543210", "654321") is True
        args, kwargs = mock_post.call_args
        assert args[0] == "https://control.msg91.com/api/v5/otp"
        assert kwargs["headers"]["authkey"] == "test-msg91-key"
        assert kwargs["params"]["mobile"] == "919876543210"
        assert kwargs["params"]["template_id"] == "tmpl_12345"

        mock_err = MagicMock(return_value=_mock_response(500, {"type": "error"}))
        with patch("httpx.post", mock_err), caplog.at_level(logging.ERROR):
            with pytest.raises(HTTPException) as exc:
                send_sms_otp("9876543210", "999999")
        assert exc.value.status_code == 502
        assert "999999" not in caplog.text
    finally:
        _clear_settings_cache()


def test_twilio_dispatch_success_and_failure(monkeypatch):
    monkeypatch.setenv("SMS_PROVIDER", "twilio")
    monkeypatch.setenv("SMS_API_KEY", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1234567890")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+15005550006")
    _clear_settings_cache()
    try:
        mock_post = MagicMock(return_value=_mock_response(201, {"sid": "SM123"}))
        with patch("httpx.post", mock_post):
            assert send_sms_otp("9876543210", "222333") is True
        args, kwargs = mock_post.call_args
        assert args[0] == "https://api.twilio.com/2010-04-01/Accounts/AC1234567890/Messages.json"
        assert kwargs["auth"] == ("AC1234567890", "twilio-auth-token")
        assert kwargs["data"]["From"] == "+15005550006"
        assert kwargs["data"]["To"] == "+919876543210"
        assert "222333" in kwargs["data"]["Body"]
    finally:
        _clear_settings_cache()


def test_send_otp_endpoint_rolls_back_on_sms_failure(monkeypatch, client, db_session):
    monkeypatch.setenv("SMS_PROVIDER", "fast2sms")
    monkeypatch.setenv("SMS_API_KEY", "test-key")
    _clear_settings_cache()
    try:
        with patch("httpx.post", side_effect=httpx.ConnectError("network down")):
            resp = client.post(
                "/api/v1/auth/send-otp",
                json={"target": "9811112222", "purpose": "VERIFY_MOBILE"},
            )
        assert resp.status_code == 502
        rows = db_session.scalars(select(OtpCode).where(OtpCode.target == "9811112222")).all()
        assert rows == []
    finally:
        _clear_settings_cache()


def test_production_sms_settings_validation():
    base = dict(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 64,
        OTP_DEV_LOG_ONLY=False,
        COOKIE_SECURE=True,
        DEBUG=False,
        DATABASE_URL="postgresql+psycopg2://u:p@localhost:5432/db",
        REDIS_URL="redis://localhost:6379/0",
        DISTRIBUTED_RATE_LIMITING=True,
        ENFORCE_OWNER_2FA=True,
        SEED_OWNER_PASSWORD="VeryStrongOwnerPassword!99",
        SEED_STAFF_PASSWORD="VeryStrongStaffPassword!99",
        FILE_ENCRYPTION_KEY="f" * 44,
        AWS_ENDPOINT_URL_S3="https://br-test.storage.c-1.ap-southeast-1.aws.neon.tech",
        AWS_ACCESS_KEY_ID="nak_live_test",
        AWS_SECRET_ACCESS_KEY="test-secret",
        NEON_BUCKET_NAME="md-fitness-private",
    )
    with pytest.raises(ValueError, match="SMS_TEMPLATE_ID"):
        Settings(**base, SMS_PROVIDER="msg91", SMS_API_KEY="k")
    with pytest.raises(ValueError, match="TWILIO_ACCOUNT_SID"):
        Settings(**base, SMS_PROVIDER="twilio", SMS_API_KEY="k")
    with pytest.raises(ValueError, match="SMS_PROVIDER"):
        Settings(**base, SMS_PROVIDER="unknown_provider", SMS_API_KEY="k")


def test_phone_change_blocked_when_sms_provider_is_none(monkeypatch, client):
    from tests.conftest import register_and_verify

    monkeypatch.setenv("SMS_PROVIDER", "none")
    monkeypatch.setenv("SMS_API_KEY", "")
    _clear_settings_cache()
    try:
        pub = client.get("/api/v1/settings/public")
        assert pub.status_code == 200
        assert pub.json()["sms_otp_enabled"] is False

        reg = register_and_verify(
            client,
            {
                "full_name": "No SMS User",
                "email": "nosms@example.com",
                "phone": "9811113333",
                "password": "MemberPass@123",
            },
        )
        tok = reg.json()["access_token"]
        r = client.post(
            "/api/v1/auth/change-contact/request",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "contact_type": "phone",
                "new_value": "9822224444",
                "current_password": "MemberPass@123",
            },
        )
        assert r.status_code == 503
        assert "sms" in r.json()["detail"].lower()
    finally:
        _clear_settings_cache()
