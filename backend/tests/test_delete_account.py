from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select

from app.core.security import utcnow
from app.core.uploads import PROOF_DIR, UPLOAD_ROOT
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


def test_member_delete_account_blocked_for_owner_and_staff(client):
    owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    staff_tok = login_token(client, "staff@test.gym", "StaffPass@123", portal="admin")

    r_owner = client.post(
        "/api/v1/customers/me/delete-account",
        json={"password": "OwnerPass@123", "confirmation": "DELETE"},
        headers=_auth(owner_tok),
    )
    assert r_owner.status_code == 403

    r_staff = client.post(
        "/api/v1/customers/me/delete-account",
        json={"password": "StaffPass@123", "confirmation": "DELETE"},
        headers=_auth(staff_tok),
    )
    assert r_staff.status_code == 403


def test_member_delete_account_validation(client):
    reg = register_and_verify(
        client,
        {
            "full_name": "Val Member",
            "email": "val.member@example.com",
            "phone": "9811111101",
            "password": "MemberPass@123",
        },
    )
    tok = reg.json()["access_token"]

    # Wrong confirmation
    r1 = client.post(
        "/api/v1/customers/me/delete-account",
        json={"password": "MemberPass@123", "confirmation": "yes"},
        headers=_auth(tok),
    )
    assert r1.status_code == 400

    # Wrong password
    r2 = client.post(
        "/api/v1/customers/me/delete-account",
        json={"password": "WrongPassword!", "confirmation": "DELETE"},
        headers=_auth(tok),
    )
    assert r2.status_code == 401


def test_member_delete_account_blocked_when_membership_active(client, db_session):
    reg = register_and_verify(
        client,
        {
            "full_name": "Active Member",
            "email": "active.member@example.com",
            "phone": "9811111102",
            "password": "MemberPass@123",
        },
    )
    tok = reg.json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "active.member@example.com"))
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))
    now = utcnow()
    db_session.add(
        Membership(
            membership_number="MDF-ACT-001",
            qr_code_token="qr-active-001",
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

    r = client.post(
        "/api/v1/customers/me/delete-account",
        json={"password": "MemberPass@123", "confirmation": "DELETE"},
        headers=_auth(tok),
    )
    assert r.status_code == 409
    assert "active" in r.json()["detail"].lower()


def test_member_delete_account_blocked_when_request_under_review(client, db_session):
    reg = register_and_verify(
        client,
        {
            "full_name": "Pending Member",
            "email": "pending.member@example.com",
            "phone": "9811111103",
            "password": "MemberPass@123",
        },
    )
    tok = reg.json()["access_token"]
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))

    with patch("app.services.notification_service.send_email_sync", return_value=False):
        r_req = client.post(
            "/api/v1/membership-requests",
            json={"plan_id": str(plan.id)},
            headers=_auth(tok),
        )
    assert r_req.status_code == 201
    req_id = r_req.json()["id"]
    mreq = db_session.get(MembershipRequest, __import__("uuid").UUID(req_id))
    mreq.status = MembershipRequestStatus.UNDER_REVIEW
    db_session.commit()

    r = client.post(
        "/api/v1/customers/me/delete-account",
        json={"password": "MemberPass@123", "confirmation": "DELETE"},
        headers=_auth(tok),
    )
    assert r.status_code == 409
    assert "under review" in r.json()["detail"].lower()


def test_member_delete_account_anonymizes_and_retains_payments(client, db_session):
    reg = register_and_verify(
        client,
        {
            "full_name": "Bye Member",
            "email": "bye.member@example.com",
            "phone": "9811111104",
            "password": "MemberPass@123",
        },
    )
    tok = reg.json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "bye.member@example.com"))
    plan = db_session.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly"))
    now = utcnow()

    # Fill profile fields
    client.put(
        "/api/v1/customers/me",
        json={
            "full_name": "Bye Member",
            "address": "123 Test Street",
            "emergency_contact_name": "Mom",
            "emergency_contact_phone": "9811119999",
            "fitness_goal": "Strength",
        },
        headers=_auth(tok),
    )

    # Create two proof files: one on REJECTED request (should be deleted), one on APPROVED (kept)
    PROOF_DIR.mkdir(parents=True, exist_ok=True)
    rej_file = PROOF_DIR / "test_delete_rej_proof.png"
    app_file = PROOF_DIR / "test_delete_app_proof.png"
    rej_file.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    app_file.write_bytes(b"\x89PNG\r\n\x1a\n" + b"1" * 16)

    rej_req = MembershipRequest(
        request_number="MDF-REJ-DEL",
        customer_id=user.id,
        plan_id=plan.id,
        plan_name_snapshot=plan.name,
        duration_days_snapshot=30,
        plan_price_snapshot=Decimal("1500.00"),
        discount_snapshot=Decimal("0.00"),
        tax_rate_snapshot=Decimal("0.00"),
        tax_amount_snapshot=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=MembershipRequestStatus.REJECTED,
        screenshot_path="proofs/test_delete_rej_proof.png",
        screenshot_mime="image/png",
        notes="Private note",
    )
    app_req = MembershipRequest(
        request_number="MDF-APP-DEL",
        customer_id=user.id,
        plan_id=plan.id,
        plan_name_snapshot=plan.name,
        duration_days_snapshot=30,
        plan_price_snapshot=Decimal("1500.00"),
        discount_snapshot=Decimal("0.00"),
        tax_rate_snapshot=Decimal("0.00"),
        tax_amount_snapshot=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=MembershipRequestStatus.APPROVED,
        screenshot_path="proofs/test_delete_app_proof.png",
        screenshot_mime="image/png",
        payment_reference="UTR123456789",
    )
    db_session.add_all([rej_req, app_req])
    db_session.flush()

    payment = Payment(
        receipt_number="RCP-DEL-001",
        membership_request_id=app_req.id,
        user_id=user.id,
        amount=Decimal("1500.00"),
        currency="INR",
        payment_method=PaymentMethod.UPI_QR,
        status=PaymentStatus.SUCCESS,
        confirmation_status=PaymentConfirmationStatus.CONFIRMED,
        offline_reference="UTR123456789",
        paid_at=now - timedelta(days=40),
    )
    membership = Membership(
        membership_number="MDF-EXP-001",
        qr_code_token="qr-deleted-test-001",
        user_id=user.id,
        plan_id=plan.id,
        source_request_id=app_req.id,
        plan_name_snapshot=plan.name,
        duration_days_snapshot=30,
        original_price_snapshot=Decimal("1500.00"),
        discount_snapshot=Decimal("0.00"),
        price_paid=Decimal("1500.00"),
        start_date=now - timedelta(days=40),
        end_date=now - timedelta(days=10),
        status=MembershipStatus.EXPIRED,
    )
    db_session.add_all([payment, membership])
    db_session.commit()

    try:
        r = client.post(
            "/api/v1/customers/me/delete-account",
            json={"password": "MemberPass@123", "confirmation": "DELETE"},
            headers=_auth(tok),
        )
        assert r.status_code == 200, r.text

        db_session.expire_all()
        deleted_user = db_session.get(User, user.id)
        assert deleted_user.is_active is False
        assert deleted_user.email.endswith("@deleted.invalid")
        assert deleted_user.phone.startswith("del-")
        assert deleted_user.customer_profile.full_name == "Deleted Member"
        assert deleted_user.customer_profile.address is None
        assert deleted_user.customer_profile.emergency_contact_phone is None

        # Payment & receipt retained
        kept_payment = db_session.scalar(select(Payment).where(Payment.receipt_number == "RCP-DEL-001"))
        assert kept_payment is not None
        assert kept_payment.amount == Decimal("1500.00")

        # Non-approved proof deleted; approved proof kept
        assert not (UPLOAD_ROOT / "proofs/test_delete_rej_proof.png").exists()
        assert (UPLOAD_ROOT / "proofs/test_delete_app_proof.png").exists()

        # Old JWT invalidated
        r_me = client.get("/api/v1/auth/me", headers=_auth(tok))
        assert r_me.status_code == 401

        # Login disabled
        r_login = client.post(
            "/api/v1/auth/login",
            json={"identifier": "bye.member@example.com", "password": "MemberPass@123"},
        )
        assert r_login.status_code == 401

        # Verify endpoint reports invalid & anonymized
        r_verify = client.get("/api/v1/memberships/verify/qr-deleted-test-001")
        assert r_verify.status_code == 200
        vdata = r_verify.json()
        assert vdata["valid"] is False
        assert vdata["status"] == "CANCELLED"
        assert vdata["member_display_name"] == "Deleted Member"

        # Card PDF blocked even for owner
        owner_tok = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
        r_pdf = client.get(f"/api/v1/memberships/{membership.id}/card.pdf", headers=_auth(owner_tok))
        assert r_pdf.status_code == 404
    finally:
        for p in (rej_file, app_file):
            if p.exists():
                p.unlink()
