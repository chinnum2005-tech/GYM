"""Tests for unified /login (owner & member), mandatory owner 2FA, and admin API denial."""

from app.core.config import get_settings
from tests.conftest import register_and_verify


def test_unified_login_owner_and_member_roles(client):
    # Owner logs in via the single /api/v1/auth/login endpoint (no portal restriction)
    r_owner = client.post(
        "/api/v1/auth/login",
        json={"identifier": "owner@test.gym", "password": "OwnerPass@123"},
    )
    assert r_owner.status_code == 200, r_owner.text
    owner_data = r_owner.json()
    assert owner_data["user"]["role"] == "OWNER"
    owner_headers = {"Authorization": f"Bearer {owner_data['access_token']}"}
    assert client.get("/api/v1/admin/dashboard", headers=owner_headers).status_code == 200

    # Member logs in via the exact same /api/v1/auth/login endpoint
    reg = register_and_verify(
        client,
        {
            "full_name": "Unified Member",
            "email": "unified.member@example.com",
            "phone": "9812347701",
            "password": "MemberPass@123",
        },
    )
    assert reg.status_code == 200
    r_member = client.post(
        "/api/v1/auth/login",
        json={"identifier": "unified.member@example.com", "password": "MemberPass@123"},
    )
    assert r_member.status_code == 200, r_member.text
    member_data = r_member.json()
    assert member_data["user"]["role"] == "CUSTOMER"


def test_unified_login_enforces_mandatory_owner_2fa(client, monkeypatch):
    monkeypatch.setenv("ENFORCE_OWNER_2FA", "true")
    get_settings.cache_clear()
    try:
        r = client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner@test.gym", "password": "OwnerPass@123"},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["requires_2fa"] is True
        assert data["enrollment_required"] is True
        assert data["challenge_token"]
        assert data["access_token"] is None
    finally:
        monkeypatch.setenv("ENFORCE_OWNER_2FA", "false")
        get_settings.cache_clear()


def test_member_denied_all_admin_apis(client):
    reg = register_and_verify(
        client,
        {
            "full_name": "Blocked Member",
            "email": "blocked.member@example.com",
            "phone": "9812347702",
            "password": "MemberPass@123",
        },
    )
    tok = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    admin_endpoints = [
        "/api/v1/admin/dashboard",
        "/api/v1/admin/customers",
        "/api/v1/admin/payments",
        "/api/v1/admin/plans",
        "/api/v1/admin/settings",
        "/api/v1/admin/audit-logs",
        "/api/v1/admin/membership-requests",
        "/api/v1/admin/staff",
        "/api/v1/admin/reports/revenue",
    ]
    for path in admin_endpoints:
        resp = client.get(path, headers=headers)
        assert resp.status_code == 403, f"Expected 403 for member on {path}, got {resp.status_code}"
