import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from tests.conftest import login_token


def test_rbac_blocks_customer_and_staff_properly(client):
    # Register a customer
    r = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Aarav Sharma",
            "email": "aarav@example.com",
            "phone": "9876543210",
            "password": "Password@123",
        },
    )
    assert r.status_code == 201
    cust_token = r.json()["access_token"]

    # Customer cannot access admin dashboard or admin plans API
    assert client.get("/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {cust_token}"}).status_code == 403
    assert client.post("/api/v1/admin/plans", headers={"Authorization": f"Bearer {cust_token}"}, json={}).status_code == 403

    # Customer cannot log into admin portal
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "aarav@example.com", "password": "Password@123", "portal": "admin"},
        ).status_code
        == 403
    )

    # Staff can view dashboard/customers/payments, but cannot modify plans or settings
    staff_token = login_token(client, "staff@test.gym", "StaffPass@123", portal="admin")
    assert client.get("/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {staff_token}"}).status_code == 200
    assert client.get("/api/v1/admin/settings", headers={"Authorization": f"Bearer {staff_token}"}).status_code == 403
    assert (
        client.post(
            "/api/v1/admin/plans",
            headers={"Authorization": f"Bearer {staff_token}"},
            json={"name": "Bad", "duration_days": 30, "original_price": 1000},
        ).status_code
        == 403
    )


def test_price_snapshot_preserved_and_coupons_validated(client):
    owner_token = login_token(client, "owner@test.gym", "OwnerPass@123", portal="admin")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    # Get Monthly plan (original price 1500)
    plans = client.get("/api/v1/plans").json()
    monthly_id = plans[0]["id"]
    assert float(plans[0]["effective_price"]) == 1500.0

    # Create 20% discount coupon SAVE20
    now = datetime.now(timezone.utc)
    c_resp = client.post(
        "/api/v1/admin/coupons",
        headers=owner_headers,
        json={
            "code": "SAVE20",
            "name": "20% Off Launch",
            "discount_type": "PERCENTAGE",
            "discount_value": 20,
            "start_date": (now - timedelta(hours=1)).isoformat(),
            "end_date": (now + timedelta(days=30)).isoformat(),
            "max_usage_limit": 100,
            "per_customer_limit": 1,
        },
    )
    assert c_resp.status_code == 201, c_resp.text

    # Register customer & create registration using SAVE20 (1500 - 20% = 1200)
    reg_user = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Meera Nair",
            "email": "meera@example.com",
            "phone": "9876500001",
            "password": "Password@123",
        },
    )
    cust_headers = {"Authorization": f"Bearer {reg_user.json()['access_token']}"}

    reg_resp = client.post(
        "/api/v1/registrations",
        headers=cust_headers,
        json={"plan_id": monthly_id, "coupon_code": "SAVE20"},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    reg = reg_resp.json()
    assert float(reg["original_price"]) == 1500.0
    assert float(reg["discount_amount"]) == 300.0
    assert float(reg["final_amount"]) == 1200.0

    # Request offline payment (Cash at Gym) -> NOT active yet
    pay_resp = client.post(
        "/api/v1/payments/offline-request",
        headers=cust_headers,
        json={"registration_id": reg["id"], "payment_method": "CASH_AT_GYM"},
    )
    assert pay_resp.status_code == 200
    payment = pay_resp.json()
    assert payment["status"] == "PENDING"
    assert client.get("/api/v1/customers/me/memberships", headers=cust_headers).json() == []

    # Staff confirms offline payment -> membership automatically activated!
    staff_token = login_token(client, "staff@test.gym", "StaffPass@123", portal="admin")
    conf = client.post(
        f"/api/v1/admin/payments/{payment['id']}/confirm-offline",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={"offline_reference": "CASH-REC-001", "internal_notes": "Paid at desk"},
    )
    assert conf.status_code == 200, conf.text
    assert conf.json()["status"] == "SUCCESS"

    memberships = client.get("/api/v1/customers/me/memberships", headers=cust_headers).json()
    assert len(memberships) == 1
    assert memberships[0]["status"] == "ACTIVE"
    assert float(memberships[0]["price_paid"]) == 1200.0

    # Owner updates plan price to 2000 -> customer sees 2000, historical membership keeps 1200!
    upd = client.put(
        f"/api/v1/admin/plans/{monthly_id}",
        headers=owner_headers,
        json={"original_price": 2000},
    )
    assert upd.status_code == 200
    live_plans = client.get("/api/v1/plans").json()
    assert float(live_plans[0]["effective_price"]) == 2000.0

    hist_memberships = client.get("/api/v1/customers/me/memberships", headers=cust_headers).json()
    assert float(hist_memberships[0]["price_paid"]) == 1200.0

    # Receipt PDF and Membership Card PDF generate real PDF bytes
    receipt_pdf = client.get(f"/api/v1/payments/{payment['id']}/receipt.pdf", headers=cust_headers)
    assert receipt_pdf.status_code == 200
    assert receipt_pdf.content.startswith(b"%PDF")

    card_pdf = client.get(f"/api/v1/memberships/{memberships[0]['id']}/card.pdf", headers=cust_headers)
    assert card_pdf.status_code == 200
    assert card_pdf.content.startswith(b"%PDF")

    # Public QR verification exposes non-sensitive status only
    qr_token = memberships[0]["qr_code_token"]
    verify_resp = client.get(f"/api/v1/memberships/verify/{qr_token}")
    assert verify_resp.status_code == 200
    assert verify_resp.json()["valid"] is True
    assert "email" not in verify_resp.json()
    assert "phone" not in verify_resp.json()


def test_razorpay_signature_and_webhook_idempotency(client, db_session):
    from app.models.entities import MembershipPlan, Payment, Registration, User
    from app.models.enums import PaymentMethod, PaymentStatus, RegistrationStatus
    from decimal import Decimal
    from sqlalchemy import select

    reg_user = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Kiran Rao",
            "email": "kiran@example.com",
            "phone": "9876599999",
            "password": "Password@123",
        },
    )
    cust_headers = {"Authorization": f"Bearer {reg_user.json()['access_token']}"}
    user = db_session.scalar(select(User).where(User.email == "kiran@example.com"))
    plan = db_session.scalar(select(MembershipPlan))

    reg = Registration(
        registration_number="REG-TEST-001",
        user_id=user.id,
        plan_id=plan.id,
        full_name="Kiran Rao",
        email="kiran@example.com",
        phone="9876599999",
        plan_name_snapshot=plan.name,
        duration_days_snapshot=plan.duration_days,
        original_price=Decimal("1500.00"),
        discount_amount=Decimal("0.00"),
        final_amount=Decimal("1500.00"),
        status=RegistrationStatus.PENDING_PAYMENT,
    )
    db_session.add(reg)
    db_session.flush()

    payment = Payment(
        receipt_number="RCP-TEST-001",
        registration_id=reg.id,
        user_id=user.id,
        amount=Decimal("1500.00"),
        currency="INR",
        payment_method=PaymentMethod.RAZORPAY,
        status=PaymentStatus.CREATED,
        gateway_order_id="order_test_12345",
    )
    db_session.add(payment)
    db_session.commit()

    # Invalid signature must be rejected
    bad = client.post(
        "/api/v1/payments/verify",
        headers=cust_headers,
        json={
            "payment_id": str(payment.id),
            "razorpay_order_id": "order_test_12345",
            "razorpay_payment_id": "pay_test_999",
            "razorpay_signature": "forged_signature",
        },
    )
    assert bad.status_code == 400

    # Valid signature succeeds & activates membership
    valid_sig = hmac.new(
        b"rzp_test_secret_456",
        b"order_test_12345|pay_test_999",
        hashlib.sha256,
    ).hexdigest()
    good = client.post(
        "/api/v1/payments/verify",
        headers=cust_headers,
        json={
            "payment_id": str(payment.id),
            "razorpay_order_id": "order_test_12345",
            "razorpay_payment_id": "pay_test_999",
            "razorpay_signature": valid_sig,
        },
    )
    assert good.status_code == 200, good.text
    assert good.json()["status"] == "SUCCESS"

    # Duplicate webhook event must NOT create duplicate membership
    wh_body = json.dumps({
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {"id": "pay_test_999", "order_id": "order_test_12345"}
            }
        },
    }).encode("utf-8")
    wh_sig = hmac.new(b"rzp_webhook_secret_789", wh_body, hashlib.sha256).hexdigest()

    wh1 = client.post(
        "/api/v1/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_001"},
    )
    assert wh1.status_code == 200
    wh2 = client.post(
        "/api/v1/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_001"},
    )
    assert wh2.status_code == 200
    assert wh2.json()["status"] == "duplicate_ignored"

    memberships = client.get("/api/v1/customers/me/memberships", headers=cust_headers).json()
    assert len(memberships) == 1
