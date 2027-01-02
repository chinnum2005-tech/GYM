"""RBAC & granular permission tests (Owner invite, live revocation, Stage-A/B member gating)."""

import io
from sqlalchemy import select

from app.models.entities import MembershipPlan
from app.models.enums import MembershipRequestStatus
from tests.conftest import login_token

def _make_valid_png() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


_VALID_PNG = _make_valid_png()


def test_scenarios_a_and_b_owner_invite_and_live_permission_revocation(client):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    oh = {"Authorization": f"Bearer {owner_tok}"}

    # Scenario A: Owner invites staff with ONLY view_dashboard & view_customers
    from unittest.mock import patch

    captured = {}
    with patch("app.api.v1.admin.send_email_sync", side_effect=lambda _to, _s, b: captured.setdefault("body", b)):
        inv = client.post(
            "/api/v1/admin/staff/invitations",
            headers=oh,
            json={
                "full_name": "Desk Staff",
                "email": "desk@mdfitness.gym",
                "phone": "9444444444",
                "designation": "Receptionist",
                "permission_keys": ["view_dashboard", "view_customers"],
            },
        )
    assert inv.status_code == 201, inv.text
    raw_token = captured["body"].split("token=")[1].split()[0]

    acc = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw_token, "password": "DeskPassword@123", "phone": "9444444444"},
    )
    assert acc.status_code == 201, acc.text
    staff_id = acc.json()["user"]["id"]
    sh = {"Authorization": f"Bearer {acc.json()['access_token']}"}

    # Scenario B: Permitted module works; unpermitted returns 403
    assert client.get("/api/v1/admin/customers", headers=sh).status_code == 200
    assert client.get("/api/v1/admin/staff", headers=sh).status_code == 403
    assert client.get("/api/v1/admin/membership-requests", headers=sh).status_code == 403

    # Owner immediately revokes view_customers -> instant 403 without re-login!
    upd = client.put(
        f"/api/v1/admin/staff/{staff_id}/permissions",
        headers=oh,
        json={"permission_keys": ["view_dashboard"]},
    )
    assert upd.status_code == 200
    assert client.get("/api/v1/admin/customers", headers=sh).status_code == 403


def test_scenarios_c_d_e_f_manual_qr_approval_and_access_gating(client, db_session):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    oh = {"Authorization": f"Bearer {owner_tok}"}

    client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=oh,
        files={"file": ("qr.png", io.BytesIO(_VALID_PNG), "image/png")},
        data={"upi_id": "mdfitness@okaxis", "upi_payee_name": "MD Fitness"},
    )

    from tests.conftest import register_and_verify

    reg = register_and_verify(
        client,
        {"full_name": "Priya", "email": "priya@mdfitness.gym", "phone": "9555555555", "password": "Password@123"},
    )
    ch = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Stage A: No active membership -> dashboard 403
    assert client.get("/api/v1/customers/me/dashboard", headers=ch).status_code == 403

    plan = db_session.scalar(select(MembershipPlan))
    mr = client.post("/api/v1/membership-requests", headers=ch, json={"plan_id": str(plan.id)})
    assert mr.status_code == 201
    req_id = mr.json()["id"]
    assert mr.json()["status"] == MembershipRequestStatus.REQUESTED.value

    # Customer cannot access /admin APIs
    assert client.get("/api/v1/admin/dashboard", headers=ch).status_code == 403

    # Owner sends QR -> customer uploads proof -> still blocked until owner approves
    assert client.post(f"/api/v1/admin/membership-requests/{req_id}/send-qr", headers=oh, json={"send_email": False}).status_code == 200
    assert (
        client.post(
            f"/api/v1/membership-requests/{req_id}/submit-proof",
            headers=ch,
            files={"screenshot": ("p.png", io.BytesIO(_VALID_PNG), "image/png")},
            data={"payment_reference": "UTR9988776655"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/customers/me/dashboard", headers=ch).status_code == 403

    # Owner approves -> Stage B active member dashboard unlocks!
    appr = client.post(
        f"/api/v1/admin/membership-requests/{req_id}/approve",
        headers=oh,
        json={"payment_reference": "UTR9988776655", "verified_in_bank": True},
    )
    assert appr.status_code == 200
    assert client.get("/api/v1/customers/me/dashboard", headers=ch).status_code == 200
