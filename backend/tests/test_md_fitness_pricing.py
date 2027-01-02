"""Regression tests for MD Fitness approved pricing, admission fee, and UPI QR request flow."""

import inspect
import io
from decimal import Decimal

from app.services import seed as seed_mod
from tests.conftest import login_token, register_and_verify

_VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_pricing_quote_request_and_manual_qr_flow_with_admission_fee(client):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    owner_headers = {"Authorization": f"Bearer {owner_tok}"}

    cust_auth = register_and_verify(
        client,
        {
            "full_name": "Pricing Member",
            "email": "pricing.member@test.gym",
            "phone": "9811112222",
            "password": "StrongPassword@123",
        },
    ).json()
    customer_headers = {"Authorization": f"Bearer {cust_auth['access_token']}"}

    # Upload owner UPI QR code
    qr_up = client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=owner_headers,
        files={"file": ("qr.png", io.BytesIO(_VALID_PNG), "image/png")},
        data={"upi_id": "mdfitness@upi", "upi_payee_name": "MD Fitness"},
    )
    assert qr_up.status_code == 200, qr_up.text

    # Create Strength plan with ₹500 admission fee
    strength_resp = client.post(
        "/api/v1/admin/plans",
        headers=owner_headers,
        json={
            "name": "Strength – 1 Month",
            "category": "STRENGTH",
            "description": "Strength floor access",
            "duration_days": 30,
            "original_price": 899,
            "admission_fee": 500,
            "facilities": ["Full strength floor"],
            "is_featured": False,
            "is_active": True,
            "sort_order": 1,
        },
    )
    assert strength_resp.status_code == 201, strength_resp.text
    strength = strength_resp.json()
    assert strength["category"] == "STRENGTH"
    assert float(strength["admission_fee"]) == 500.0
    assert float(strength["total_with_admission"]) == 1399.0

    # Create PT plan with ₹0 admission fee
    pt_resp = client.post(
        "/api/v1/admin/plans",
        headers=owner_headers,
        json={
            "name": "PT Standard – 1 Month",
            "category": "PT_STANDARD",
            "description": "1-on-1 Personal Training",
            "duration_days": 30,
            "original_price": 8000,
            "admission_fee": 0,
            "facilities": ["Dedicated trainer"],
            "is_featured": False,
            "is_active": True,
            "sort_order": 2,
        },
    )
    assert pt_resp.status_code == 201, pt_resp.text
    pt = pt_resp.json()
    assert float(pt["admission_fee"]) == 0.0
    assert float(pt["total_with_admission"]) == 8000.0

    # Quotes include admission fee accurately
    qs = client.post("/api/v1/plans/quote", json={"plan_id": strength["id"]}).json()
    assert float(qs["original_price"]) == 899.0
    assert float(qs["admission_fee"]) == 500.0
    assert float(qs["final_amount"]) == 1399.0

    qp = client.post("/api/v1/plans/quote", json={"plan_id": pt["id"]}).json()
    assert float(qp["original_price"]) == 8000.0
    assert float(qp["admission_fee"]) == 0.0
    assert float(qp["final_amount"]) == 8000.0

    # Customer submits payment request for Strength – 1 Month (no auto activation)
    req_resp = client.post(
        "/api/v1/membership-requests",
        headers=customer_headers,
        json={"plan_id": strength["id"], "notes": "Morning slot"},
    )
    assert req_resp.status_code == 201, req_resp.text
    mreq = req_resp.json()
    assert mreq["status"] == "REQUESTED"
    assert float(mreq["plan_price_snapshot"]) == 899.0
    assert float(mreq["admission_fee_snapshot"]) == 500.0
    assert float(mreq["final_amount"]) == 1399.0
    assert mreq["activated_membership_number"] is None

    # Owner updates plan price & admission fee -> existing request snapshot stays immutable
    upd = client.put(
        f"/api/v1/admin/plans/{strength['id']}",
        headers=owner_headers,
        json={"original_price": 999, "admission_fee": 750},
    )
    assert upd.status_code == 200
    assert float(upd.json()["total_with_admission"]) == 1749.0

    refetched = client.get(f"/api/v1/membership-requests/{mreq['id']}", headers=customer_headers).json()
    assert float(refetched["plan_price_snapshot"]) == 899.0
    assert float(refetched["admission_fee_snapshot"]) == 500.0
    assert float(refetched["final_amount"]) == 1399.0

    # Owner sends QR -> member uploads proof -> still NOT active until owner approves
    sent = client.post(
        f"/api/v1/admin/membership-requests/{mreq['id']}/send-qr",
        headers=owner_headers,
        json={"send_email": False},
    )
    assert sent.status_code == 200
    assert sent.json()["status"] == "QR_SENT"

    proof = client.post(
        f"/api/v1/membership-requests/{mreq['id']}/submit-proof",
        headers=customer_headers,
        data={"payment_reference": "UTR9876543210"},
        files={"screenshot": ("proof.png", io.BytesIO(_VALID_PNG), "image/png")},
    )
    assert proof.status_code == 200
    assert proof.json()["status"] == "PAYMENT_SUBMITTED"
    assert proof.json()["activated_membership_number"] is None

    # Owner verifies bank transaction & approves -> membership activates with exact 1399 snapshot
    approved = client.post(
        f"/api/v1/admin/membership-requests/{mreq['id']}/approve",
        headers=owner_headers,
        json={"verified_in_bank": True, "payment_method": "UPI_QR", "admin_notes": "Verified ₹1,399"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["activated_membership_number"] is not None

    memberships = client.get("/api/v1/customers/me/memberships", headers=customer_headers).json()
    assert len(memberships) == 1
    assert memberships[0]["status"] == "ACTIVE"
    assert float(memberships[0]["price_paid"]) == 1399.0


def test_seed_catalog_has_exact_approved_plans_and_no_cardio():
    expected_slugs = (
        "strength-1-month",
        "strength-3-months",
        "strength-6-months",
        "strength-12-months",
        "crossfit-1-month",
        "crossfit-3-months",
        "crossfit-6-months",
        "crossfit-12-months",
        "pt-standard-1-month",
        "pt-standard-3-months",
        "pt-transformation-1-month",
        "pt-transformation-3-months",
    )
    src = inspect.getsource(seed_mod.seed_database)
    assert "Cardio pricing/inclusion pending confirmation" in src
    for slug in expected_slugs:
        assert slug in src
    assert "cardio-1-month" not in src
