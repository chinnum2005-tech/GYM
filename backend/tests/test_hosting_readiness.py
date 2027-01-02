"""Regression tests for the hosting-readiness fixes."""

from unittest.mock import patch

from app.core import uploads
from tests.conftest import register_and_verify

API = "/api/v1"


def _member(client):
    reg = register_and_verify(
        client,
        {"full_name": "Del Member", "email": "del@example.com", "phone": "9811111199", "password": "MemberPass@123"},
    )
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


def test_delete_account_password_guessing_is_rate_limited(client):
    headers = _member(client)
    body = {"password": "wrong-password", "confirmation": "DELETE"}
    codes = [client.post(f"{API}/customers/me/delete-account", json=body, headers=headers).status_code for _ in range(8)]
    assert 429 in codes


def test_delete_account_clears_the_refresh_cookie_on_its_real_path(client):
    headers = _member(client)
    r = client.post(
        f"{API}/customers/me/delete-account",
        json={"password": "MemberPass@123", "confirmation": "DELETE"},
        headers=headers,
    )
    assert r.status_code == 200
    assert f"path={API}/auth" in r.headers.get("set-cookie", "").lower()


def test_liveness_does_not_touch_dependencies(client):
    with patch("app.main.engine.connect", side_effect=RuntimeError("db down")):
        assert client.get("/health/live").status_code == 200


def test_readiness_reports_failing_dependencies_without_internals(client):
    with patch("app.main.engine.connect", side_effect=RuntimeError("secret-host.internal refused")):
        r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["database"] == "unreachable"
    assert "secret-host" not in r.text


def test_alembic_accepts_percent_encoded_database_password(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    env = dict(os.environ, DATABASE_URL="postgresql://user:p%40ss@127.0.0.1:1/db", ENVIRONMENT="testing")
    run = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert "interpolation" not in run.stderr


def test_storage_client_only_sends_checksums_when_required(monkeypatch):
    """S3-compatible stores (R2, Neon) do not all accept boto3's default checksum headers."""
    cfg = uploads.get_settings()
    for key, value in {
        "AWS_ENDPOINT_URL_S3": "https://example.invalid",
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "NEON_BUCKET_NAME": "bucket",
        "AWS_REGION": "auto",
    }.items():
        monkeypatch.setattr(cfg, key, value)
    config = uploads._get_s3_client().meta.config
    assert config.request_checksum_calculation == "when_required"
    assert config.response_checksum_validation == "when_required"
