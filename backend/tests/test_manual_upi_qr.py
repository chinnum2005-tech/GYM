"""End-to-end tests for MD Fitness manual UPI QR-code payment workflow."""

import io
from decimal import Decimal

from sqlalchemy import select

from app.models.entities import AuditLog, Membership, MembershipPlan, Payment, Permission, StaffPermission, User
from app.models.enums import MembershipRequestStatus, PaymentMethod, PaymentStatus
from tests.conftest import login_token

# Minimal valid 1x1 PNG image bytes
_VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _register(client, name: str, email: str, phone: str) -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={"full_name": name, "email": email, "phone": phone, "password": "StrongPassword@123"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_razorpay_endpoints_completely_removed(client):
    assert client.post("/api/v1/payments/create-order", json={}).status_code in (404, 405)
    assert client.post("/api/v1/payments/verify", json={}).status_code in (404, 405)
    assert client.post("/api/v1/webhooks/razorpay", content=b"{}").status_code == 404


def test_gym_name_defaults_to_md_fitness(client):
    r = client.get("/api/v1/settings/public")
    assert r.status_code == 200
    assert r.json()["gym_name"] == "MD Fitness"
    assert "razorpay_key_id" not in r.json()
    assert "online_payment_enabled" not in r.json()


def test_qr_upload_validates_type_and_size(client):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    oh = {"Authorization": f"Bearer {owner_tok}"}

    # Fake HTML/SVG disguised as PNG must be rejected (magic-byte check!)
    bad_type = client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=oh,
        files={"file": ("evil.png", io.BytesIO(b"<script>alert(1)</script>"), "image/png")},
        data={"upi_id": "mdfitness@okaxis"},
    )
    assert bad_type.status_code == 400

    # Oversized (> 5 MB) payload rejected with 413
    oversized = _VALID_PNG + (b"\x00" * (5 * 1024 * 1024 + 100))
    big = client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=oh,
        files={"file": ("big.png", io.BytesIO(oversized), "image/png")},
    )
    assert big.status_code == 413

    # Valid PNG succeeds
    ok = client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=oh,
        files={"file": ("owner-qr.png", io.BytesIO(_VALID_PNG), "image/png")},
        data={"upi_id": "mdfitness@okaxis", "upi_payee_name": "MD Fitness"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["upi_qr_configured"] is True
    assert ok.json()["upi_id"] == "mdfitness@okaxis"


def test_full_manual_upi_qr_lifecycle_and_security(client, db_session):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    oh = {"Authorization": f"Bearer {owner_tok}"}

    # Remove confirm_payments from staff to test unauthorized approval block
    staff = db_session.scalar(select(User).where(User.email == "staff@test.gym"))
    perm_confirm = db_session.scalar(select(Permission).where(Permission.permission_key == "confirm_payments"))
    sp = db_session.scalar(
        select(StaffPermission).where(
            StaffPermission.staff_id == staff.id,
            StaffPermission.permission_id == perm_confirm.id,
        )
    )
    if sp:
        db_session.delete(sp)
        db_session.commit()
    staff_tok = login_token(client, "staff@test.gym", "StaffPass@123", portal="admin")
    sh = {"Authorization": f"Bearer {staff_tok}"}

    # Owner uploads UPI QR code
    up = client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=oh,
        files={"file": ("qr.png", io.BytesIO(_VALID_PNG), "image/png")},
        data={"upi_id": "mdfitness@upi", "upi_payee_name": "MD Fitness"},
    )
    assert up.status_code == 200

    # Member A & Member B register
    alice = _register(client, "Alice Member", "alice.qr@test.com", "9100000001")
    bob = _register(client, "Bob Other", "bob.qr@test.com", "9100000002")
    ah = {"Authorization": f"Bearer {alice['access_token']}"}
    bh = {"Authorization": f"Bearer {bob['access_token']}"}

    plan = db_session.scalar(select(MembershipPlan))

    # 1. Alice submits Payment Request -> REQUESTED
    req_r = client.post("/api/v1/membership-requests", headers=ah, json={"plan_id": str(plan.id)})
    assert req_r.status_code == 201, req_r.text
    req_id = req_r.json()["id"]
    assert req_r.json()["status"] == MembershipRequestStatus.REQUESTED.value
    # Dashboard strictly locked!
    assert client.get("/api/v1/customers/me/dashboard", headers=ah).status_code == 403
    # QR not yet accessible before admin sends it
    assert client.get(f"/api/v1/membership-requests/{req_id}/qr-image", headers=ah).status_code == 403

    # 2. Admin sees the request
    admin_list = client.get("/api/v1/admin/membership-requests?status=REQUESTED", headers=oh)
    assert admin_list.status_code == 200
    assert any(r["id"] == req_id for r in admin_list.json())

    # 3. Owner sends UPI QR code -> QR_SENT
    send_qr = client.post(
        f"/api/v1/admin/membership-requests/{req_id}/send-qr",
        headers=oh,
        json={"admin_notes": "Pay via PhonePe / GPay", "send_email": False},
    )
    assert send_qr.status_code == 200, send_qr.text
    assert send_qr.json()["status"] == MembershipRequestStatus.QR_SENT.value
    # Alice can view QR; Bob CANNOT!
    assert client.get(f"/api/v1/membership-requests/{req_id}/qr-image", headers=ah).status_code == 200
    assert client.get(f"/api/v1/membership-requests/{req_id}/qr-image", headers=bh).status_code == 403

    # 4. Alice uploads screenshot + UTR -> PAYMENT_SUBMITTED (NOT ACTIVE!)
    proof = client.post(
        f"/api/v1/membership-requests/{req_id}/submit-proof",
        headers=ah,
        files={"screenshot": ("receipt.png", io.BytesIO(_VALID_PNG), "image/png")},
        data={"payment_reference": "UTR436512345678", "proof_notes": "Paid via GPay"},
    )
    assert proof.status_code == 200, proof.text
    assert proof.json()["status"] == MembershipRequestStatus.PAYMENT_SUBMITTED.value
    assert proof.json()["has_screenshot"] is True
    # Screenshot alone MUST NEVER activate membership!
    assert client.get("/api/v1/customers/me/dashboard", headers=ah).status_code == 403
    # Bob CANNOT view Alice's screenshot or request
    assert client.get(f"/api/v1/membership-requests/{req_id}/screenshot", headers=bh).status_code == 403
    assert client.get(f"/api/v1/membership-requests/{req_id}", headers=bh).status_code == 403
    # Owner CAN view screenshot
    shot = client.get(f"/api/v1/membership-requests/{req_id}/screenshot", headers=oh)
    assert shot.status_code == 200 and shot.headers["content-type"] == "image/png"
    assert shot.headers["x-content-type-options"] == "nosniff"

    # 5. Unauthorized staff & member CANNOT approve
    assert (
        client.post(
            f"/api/v1/admin/membership-requests/{req_id}/approve",
            headers=sh,
            json={"payment_reference": "UTR436512345678", "verified_in_bank": True},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/admin/membership-requests/{req_id}/approve",
            headers=ah,
            json={"payment_reference": "UTR436512345678", "verified_in_bank": True},
        ).status_code
        == 403
    )

    # 6. Admin marks UNDER_REVIEW -> still NOT active
    rev = client.post(f"/api/v1/admin/membership-requests/{req_id}/under-review", headers=oh, json={})
    assert rev.status_code == 200
    assert rev.json()["status"] == MembershipRequestStatus.UNDER_REVIEW.value
    assert client.get("/api/v1/customers/me/dashboard", headers=ah).status_code == 403

    # 7. Approval without verified_in_bank=true is blocked (400)
    unver = client.post(
        f"/api/v1/admin/membership-requests/{req_id}/approve",
        headers=oh,
        json={"payment_reference": "UTR436512345678", "verified_in_bank": False},
    )
    assert unver.status_code == 400

    # 8. Owner approves after verifying bank transaction -> APPROVED & ACTIVE!
    appr = client.post(
        f"/api/v1/admin/membership-requests/{req_id}/approve",
        headers=oh,
        json={"payment_reference": "UTR436512345678", "verified_in_bank": True, "admin_notes": "Seen in SBI statement"},
    )
    assert appr.status_code == 200, appr.text
    assert appr.json()["status"] == MembershipRequestStatus.APPROVED.value
    assert appr.json()["activated_membership_number"].startswith("MDF-")
    assert client.get("/api/v1/customers/me/dashboard", headers=ah).status_code == 200

    # 9. Duplicate approval strictly prevented (409)
    dup = client.post(
        f"/api/v1/admin/membership-requests/{req_id}/approve",
        headers=oh,
        json={"payment_reference": "UTR436512345678", "verified_in_bank": True},
    )
    assert dup.status_code == 409

    # Audit log recorded approval
    audit_actions = {a.action for a in db_session.scalars(select(AuditLog)).all()}
    assert "SEND_UPI_QR" in audit_actions
    assert "SUBMIT_PAYMENT_PROOF" in audit_actions
    assert "APPROVE_PAYMENT_AND_ACTIVATE_MEMBERSHIP" in audit_actions


def test_rejected_payment_does_not_activate_membership(client, db_session):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    oh = {"Authorization": f"Bearer {owner_tok}"}
    client.post(
        "/api/v1/admin/settings/upi-qr",
        headers=oh,
        files={"file": ("qr.png", io.BytesIO(_VALID_PNG), "image/png")},
        data={"upi_id": "mdfitness@upi"},
    )

    charlie = _register(client, "Charlie Reject", "charlie@test.com", "9100000003")
    ch = {"Authorization": f"Bearer {charlie['access_token']}"}
    plan = db_session.scalar(select(MembershipPlan))

    req_id = client.post("/api/v1/membership-requests", headers=ch, json={"plan_id": str(plan.id)}).json()["id"]
    assert client.post(f"/api/v1/admin/membership-requests/{req_id}/send-qr", headers=oh, json={"send_email": False}).status_code == 200
    assert (
        client.post(
            f"/api/v1/membership-requests/{req_id}/submit-proof",
            headers=ch,
            data={"payment_reference": "FAKE12345"},
        ).status_code
        == 200
    )

    rej = client.post(
        f"/api/v1/admin/membership-requests/{req_id}/reject",
        headers=oh,
        json={"reason": "UTR not found in bank account."},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == MembershipRequestStatus.REJECTED.value
    # Membership MUST NOT exist or activate
    assert client.get("/api/v1/customers/me/dashboard", headers=ch).status_code == 403
    from uuid import UUID

    assert db_session.scalar(select(Membership).where(Membership.user_id == UUID(charlie["user"]["id"]))) is None
    pay = db_session.scalar(select(Payment).where(Payment.offline_reference == "FAKE12345"))
    assert pay is not None and pay.status == PaymentStatus.FAILED
