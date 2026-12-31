"""End-to-end tests for updated PRD Scenarios A–F."""

import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from tests.conftest import login_token


def _sign_webhook(body: bytes) -> str:
    return hmac.new(b"rzp_webhook_secret_789", body, hashlib.sha256).hexdigest()


def test_scenarios_a_and_b_owner_invite_and_live_permission_revocation(client):
    owner_headers = {"Authorization": f"Bearer {login_token(client, 'owner@test.gym', 'OwnerPass@123', 'admin')}"}

    # Scenario A: Owner invites Staff A with ONLY view_dashboard, view_customers, view_membership_requests, send_payment_links
    inv_resp = client.post(
        "/api/v1/admin/staff/invitations",
        headers=owner_headers,
        json={
            "full_name": "Staff Alpha",
            "email": "alpha@apexiron.gym",
            "phone": "9666666661",
            "designation": "Membership Coordinator",
            "permission_keys": [
                "view_dashboard",
                "view_customers",
                "view_membership_requests",
                "send_payment_links",
            ],
        },
    )
    assert inv_resp.status_code == 201, inv_resp.text
    inv = inv_resp.json()
    # Extract single-use token from dev_invite_url? Actually tests run with ENVIRONMENT=testing,
    # so invoke accept directly via generating token? Wait — let's check via patching ENVIRONMENT="development"
    assert inv["status"] == "PENDING"

    # Re-issue invite with development mode enabled so we get the real raw token link
    with patch("app.api.v1.admin.settings") as mock_settings:
        mock_settings.FRONTEND_BASE_URL = "http://localhost:5173"
        mock_settings.APP_NAME = "Apex Iron Gym"
        mock_settings.ENVIRONMENT = "development"
        inv_resp2 = client.post(
            "/api/v1/admin/staff/invitations",
            headers=owner_headers,
            json={
                "full_name": "Staff Alpha",
                "email": "alpha@apexiron.gym",
                "phone": "9666666661",
                "designation": "Membership Coordinator",
                "permission_keys": [
                    "view_dashboard",
                    "view_customers",
                    "view_membership_requests",
                    "send_payment_links",
                ],
            },
        )
    assert inv_resp2.status_code == 201
    dev_url = inv_resp2.json()["dev_invite_url"]
    assert dev_url
    raw_token = parse_qs(urlparse(dev_url).query)["token"][0]

    # Verify token & accept invitation
    assert client.get(f"/api/v1/auth/invitations/verify?token={raw_token}").status_code == 200
    accept_resp = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw_token, "password": "AlphaPass@123", "phone": "9666666661"},
    )
    assert accept_resp.status_code == 201, accept_resp.text
    staff_a_token = accept_resp.json()["access_token"]
    staff_a_id = accept_resp.json()["user"]["id"]
    staff_a_headers = {"Authorization": f"Bearer {staff_a_token}"}

    # Single-use token MUST fail on replay
    assert client.get(f"/api/v1/auth/invitations/verify?token={raw_token}").status_code == 400

    # Scenario B: Staff A accesses authorized APIs -> 200; unauthorized APIs -> 403
    assert client.get("/api/v1/admin/dashboard", headers=staff_a_headers).status_code == 200
    assert client.get("/api/v1/admin/customers", headers=staff_a_headers).status_code == 200
    assert client.get("/api/v1/admin/membership-requests", headers=staff_a_headers).status_code == 200
    assert client.get("/api/v1/admin/payments", headers=staff_a_headers).status_code == 403
    assert client.get("/api/v1/admin/settings", headers=staff_a_headers).status_code == 403
    assert client.get("/api/v1/admin/audit-logs", headers=staff_a_headers).status_code == 403

    # Owner immediately revokes view_membership_requests -> instant 403 (no re-login!)
    upd_perms = client.put(
        f"/api/v1/admin/staff/{staff_a_id}/permissions",
        headers=owner_headers,
        json={"permission_keys": ["view_dashboard", "view_customers"]},
    )
    assert upd_perms.status_code == 200
    assert client.get("/api/v1/admin/membership-requests", headers=staff_a_headers).status_code == 403

    # Owner deactivates Staff A -> immediate 401 on further authenticated requests
    deact = client.put(
        f"/api/v1/admin/staff/{staff_a_id}",
        headers=owner_headers,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert client.get("/api/v1/admin/dashboard", headers=staff_a_headers).status_code == 401

    # Owner cannot create a SECOND owner account
    bad_owner = client.post(
        "/api/v1/admin/staff",
        headers=owner_headers,
        json={
            "full_name": "Evil Owner",
            "email": "evil@owner.gym",
            "phone": "9999999990",
            "password": "Password@123",
            "role": "OWNER",
            "designation": "Fake Owner",
        },
    )
    assert bad_owner.status_code == 403


def test_scenarios_c_d_e_f_full_approval_payment_link_and_activation(client):
    owner_headers = {"Authorization": f"Bearer {login_token(client, 'owner@test.gym', 'OwnerPass@123', 'admin')}"}
    plans = client.get("/api/v1/plans").json()
    monthly_id = plans[0]["id"]

    # Scenario C: Customer registers & submits membership request -> NO member dashboard access
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Priya Verma",
            "email": "priya@example.com",
            "phone": "9777777771",
            "password": "Password@123",
        },
    )
    assert reg_resp.status_code == 201
    cust_headers = {"Authorization": f"Bearer {reg_resp.json()['access_token']}"}

    # Member-only Stage B endpoints strictly blocked (403)
    assert client.get("/api/v1/customers/me/dashboard", headers=cust_headers).status_code == 403
    assert client.get("/api/v1/customers/me/benefits", headers=cust_headers).status_code == 403

    # Submit request
    req_resp = client.post(
        "/api/v1/membership-requests",
        headers=cust_headers,
        json={"plan_id": monthly_id, "notes": "Morning batch preferred"},
    )
    assert req_resp.status_code == 201, req_resp.text
    mreq = req_resp.json()
    assert mreq["status"] == "PENDING_ADMIN_REVIEW"
    assert float(mreq["final_amount"]) == 1500.0

    # Duplicate open request blocked (409)
    dup_req = client.post("/api/v1/membership-requests", headers=cust_headers, json={"plan_id": monthly_id})
    assert dup_req.status_code == 409

    # Confirming payment BEFORE approval/verification MUST fail (400)
    assert (
        client.post(f"/api/v1/admin/membership-requests/{mreq['id']}/confirm-payment", headers=owner_headers, json={}).status_code
        == 400
    )

    # Scenario D: Admin approves request & generates Razorpay Payment Link
    appr = client.post(f"/api/v1/admin/membership-requests/{mreq['id']}/approve", headers=owner_headers)
    assert appr.status_code == 200
    assert appr.json()["status"] == "APPROVED"

    mock_rzp = MagicMock()
    mock_rzp.status_code = 200
    mock_rzp.json.return_value = {"id": "plink_test_001", "short_url": "https://rzp.io/i/mocktest01"}
    with patch("app.services.membership_request_service.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.return_value = mock_rzp
        link_resp = client.post(
            f"/api/v1/admin/membership-requests/{mreq['id']}/payment-link",
            headers=owner_headers,
            json={"expires_hours": 72, "send_email": True},
        )
    assert link_resp.status_code == 201, link_resp.text
    assert link_resp.json()["payment_url"] == "https://rzp.io/i/mocktest01"

    # Preventing duplicate active payment links (409)
    assert (
        client.post(
            f"/api/v1/admin/membership-requests/{mreq['id']}/payment-link",
            headers=owner_headers,
            json={"expires_hours": 72},
        ).status_code
        == 409
    )

    # Razorpay webhook reports payment_link.paid -> verified, AWAITING_ADMIN_CONFIRMATION, NOT yet active!
    wh_body = json.dumps({
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {"entity": {"id": "plink_test_001", "amount_paid": 150000}},
            "payment": {"entity": {"id": "pay_plink_001", "amount": 150000}},
        },
    }).encode("utf-8")
    wh_resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": _sign_webhook(wh_body), "X-Razorpay-Event-Id": "evt_plink_1"},
    )
    assert wh_resp.status_code == 200
    assert wh_resp.json()["status"] == "processed"

    access_mid = client.get("/api/v1/customers/me/access-status", headers=cust_headers).json()
    assert access_mid["access_stage"] == "PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION"
    assert access_mid["has_active_membership"] is False
    # CRITICAL: Member Dashboard MUST STILL BE BLOCKED until explicit admin confirmation!
    assert client.get("/api/v1/customers/me/dashboard", headers=cust_headers).status_code == 403

    # Scenario E: Admin confirms verified payment -> membership activated atomically!
    confirm_resp = client.post(
        f"/api/v1/admin/membership-requests/{mreq['id']}/confirm-payment",
        headers=owner_headers,
        json={},
    )
    assert confirm_resp.status_code == 200, confirm_resp.text
    assert confirm_resp.json()["status"] == "ACTIVATED"
    assert confirm_resp.json()["activated_membership_number"].startswith("AIG-")

    # Customer NOW has full Member Dashboard, Benefits, and Card PDF access!
    dash = client.get("/api/v1/customers/me/dashboard", headers=cust_headers)
    assert dash.status_code == 200
    membership_id = dash.json()["membership"]["id"]
    assert client.get("/api/v1/customers/me/benefits", headers=cust_headers).status_code == 200
    card_pdf = client.get(f"/api/v1/memberships/{membership_id}/card.pdf", headers=cust_headers)
    assert card_pdf.status_code == 200 and card_pdf.content.startswith(b"%PDF")

    # Scenario F: Customer attempting admin access or role escalation is strictly rejected
    assert client.get("/api/v1/admin/membership-requests", headers=cust_headers).status_code == 403
    client.put("/api/v1/customers/me", headers=cust_headers, json={"full_name": "Priya V", "role": "OWNER"})
    me_after = client.get("/api/v1/auth/me", headers=cust_headers).json()
    assert me_after["role"] == "CUSTOMER"
