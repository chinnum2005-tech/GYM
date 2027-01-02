"""Regression tests for the findings of the complete security audit (SEC-xx ids match the report)."""

from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.events import event_broker
from app.core.rate_limit import client_ip, rate_limiter
from app.core.security import hash_password, utcnow
from app.core.totp import generate_totp_code
from app.models.entities import (
    AuditLog,
    Coupon,
    CouponRedemption,
    GymSettings,
    Membership,
    MembershipPlan,
    Payment,
    Permission,
    StaffPermission,
    User,
)
from app.models.enums import DiscountType, PaymentStatus, UserRole
from tests.conftest import login_token

API = "/api/v1"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _owner(client):
    return _auth(login_token(client, "owner@test.gym", "OwnerPass@123"))


def _staff(client, db, *perms: str):
    """Replace the seeded staff member's permissions with exactly `perms`."""
    staff = db.scalar(select(User).where(User.email == "staff@test.gym"))
    for row in db.scalars(select(StaffPermission).where(StaffPermission.staff_id == staff.id)).all():
        db.delete(row)
    db.flush()
    for key in perms:
        perm = db.scalar(select(Permission).where(Permission.permission_key == key))
        db.add(StaffPermission(staff_id=staff.id, permission_id=perm.id))
    db.commit()
    return _auth(login_token(client, "staff@test.gym", "StaffPass@123"))


def _customer(client, db, n: int = 1):
    user = User(
        email=f"cust{n}@test.gym",
        phone=f"98000000{n:02d}",
        password_hash=hash_password("CustPass@123"),
        role=UserRole.CUSTOMER,
        is_email_verified=True,
    )
    db.add(user)
    db.commit()
    return _auth(login_token(client, user.email, "CustPass@123"))


def _enable_qr(db):
    gs = db.scalar(select(GymSettings))
    gs.upi_qr_image_path = "qr/test.png"
    db.commit()


def _plan_id(db):
    return str(db.scalar(select(MembershipPlan).where(MembershipPlan.slug == "monthly")).id)


def _request(client, db, headers, coupon=None):
    r = client.post(f"{API}/membership-requests", json={"plan_id": _plan_id(db), "coupon_code": coupon}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _to_submitted(client, db, headers, owner, ref: str, coupon=None):
    _enable_qr(db)
    rid = _request(client, db, headers, coupon)
    r = client.post(f"{API}/admin/membership-requests/{rid}/send-qr", json={"send_email": False}, headers=owner)
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/membership-requests/{rid}/submit-proof", data={"payment_reference": ref}, headers=headers)
    assert r.status_code == 200, r.text
    return rid


def _approve(client, rid, headers):
    return client.post(
        f"{API}/admin/membership-requests/{rid}/approve", json={"verified_in_bank": True}, headers=headers
    )


def _coupon(db, code="SAVE10"):
    c = Coupon(
        code=code,
        name="Save",
        discount_type=DiscountType.PERCENTAGE,
        discount_value=10,
        start_date=utcnow() - timedelta(days=1),
        end_date=utcnow() + timedelta(days=1),
    )
    db.add(c)
    db.commit()
    return c


# SEC-01 client IP spoofing
def test_forwarded_header_ignored_without_trusted_proxy(client, db_session):
    for i in range(25):
        r = client.post(
            f"{API}/auth/login",
            json={"identifier": f"nobody{i}@test.gym", "password": "x"},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        )
        if r.status_code == 429:
            break
    assert r.status_code == 429


def test_client_ip_takes_entry_added_by_trusted_proxy(monkeypatch):
    class Req:
        headers = {"x-forwarded-for": "6.6.6.6, 203.0.113.9"}
        client = type("C", (), {"host": "10.1.1.1"})()

    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_COUNT", 1)
    assert client_ip(Req()) == "203.0.113.9"
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_COUNT", 0)
    assert client_ip(Req()) == "10.1.1.1"


# SEC-02 environment defaults
@pytest.mark.parametrize("env", ["production", "prod", "staging"])
def test_non_dev_environments_enforce_production_rules(env):
    with pytest.raises(ValueError):
        Settings(_env_file=None, ENVIRONMENT=env, SECRET_KEY="short")


def test_environment_defaults_to_production():
    assert Settings.model_fields["ENVIRONMENT"].default == "production"


# SEC-03 SSE leaks
def test_event_broker_publishes_no_payload():
    sent = []

    class Q:
        def full(self):
            return False

        def put_nowait(self, m):
            sent.append(m)

    q = Q()
    event_broker._subscribers.add(q)
    loop, event_broker._loop = event_broker._loop, None
    try:
        event_broker.publish("notification", {"user_id": "abc", "title": "private"})
    finally:
        event_broker._subscribers.discard(q)
        event_broker._loop = loop
    assert sent and "private" not in str(sent) and "abc" not in str(sent)


# SEC-04 staff object-level authorization
def test_staff_without_permission_cannot_read_customer_objects(client, db_session):
    owner = _owner(client)
    cust = _customer(client, db_session)
    rid = _to_submitted(client, db_session, cust, owner, "UTR-IDOR-1")
    assert _approve(client, rid, owner).status_code == 200
    payment = db_session.scalar(select(Payment))
    membership = db_session.scalar(select(Membership))
    reg = client.post(f"{API}/registrations", json={"plan_id": _plan_id(db_session)}, headers=cust).json()

    staff = _staff(client, db_session)
    for path in (
        f"/payments/{payment.id}",
        f"/payments/{payment.id}/receipt.pdf",
        f"/memberships/{membership.id}/card.pdf",
        f"/registrations/{reg['id']}",
    ):
        assert client.get(API + path, headers=staff).status_code == 403, path
        assert client.get(API + path, headers=cust).status_code == 200, path
        assert client.get(API + path, headers=owner).status_code == 200, path
    other = _customer(client, db_session, 2)
    assert client.get(f"{API}/payments/{payment.id}", headers=other).status_code == 403


# SEC-05 UPI destination is owner-only
def test_staff_cannot_redirect_upi_payments(client, db_session):
    staff = _staff(client, db_session, "manage_gym_settings")
    r = client.post(f"{API}/admin/settings/upi-qr", files={"file": ("q.png", BytesIO(PNG), "image/png")}, headers=staff)
    assert r.status_code == 403
    assert client.put(f"{API}/admin/settings", json={"upi_id": "thief@upi"}, headers=staff).status_code == 403
    assert client.put(f"{API}/admin/settings", json={"tagline": "New tagline"}, headers=staff).status_code == 200
    owner = _owner(client)
    assert client.put(f"{API}/admin/settings", json={"upi_id": "owner@upi"}, headers=owner).status_code == 200
    log = db_session.scalars(select(AuditLog).where(AuditLog.action == "UPDATE_SETTINGS")).all()[-1]
    assert log.new_value.get("upi_id") == "owner@upi"


# SEC-06 staff cannot take over a customer by changing their sign-in identity
def test_staff_cannot_change_customer_login_identity(client, db_session):
    _customer(client, db_session)
    u = db_session.scalar(select(User).where(User.email == "cust1@test.gym"))
    staff = _staff(client, db_session, "manage_customers", "view_customers")
    assert client.put(f"{API}/admin/customers/{u.id}", json={"email": "evil@x.com"}, headers=staff).status_code == 403
    assert client.put(f"{API}/admin/customers/{u.id}", json={"phone": "9111111111"}, headers=staff).status_code == 403
    same = {"email": u.email, "phone": u.phone, "full_name": "Renamed"}
    assert client.put(f"{API}/admin/customers/{u.id}", json=same, headers=staff).status_code == 200


# SEC-07 coupons on membership requests
def test_approving_a_request_with_a_coupon_activates_and_records_redemption(client, db_session):
    owner = _owner(client)
    coupon = _coupon(db_session)
    rid = _to_submitted(client, db_session, _customer(client, db_session), owner, "UTR-CPN-1", "SAVE10")
    r = _approve(client, rid, owner)
    assert r.status_code == 200, r.text
    assert db_session.scalar(select(CouponRedemption).where(CouponRedemption.coupon_id == coupon.id))


# SEC-08 duplicate transaction references
def test_same_transaction_reference_cannot_activate_twice(client, db_session):
    owner = _owner(client)
    first = _to_submitted(client, db_session, _customer(client, db_session, 1), owner, "UTR-DUP-9")
    second = _to_submitted(client, db_session, _customer(client, db_session, 2), owner, "utr-dup-9")
    assert _approve(client, first, owner).status_code == 200
    assert _approve(client, second, owner).status_code == 409


# SEC-09 legacy confirm endpoint is removed (404) and /approve requires explicit bank verification
def test_confirm_payment_requires_explicit_verification(client, db_session):
    owner = _owner(client)
    rid = _to_submitted(client, db_session, _customer(client, db_session), owner, "UTR-CONF-1")
    legacy = client.post(f"{API}/admin/membership-requests/{rid}/confirm-payment", json={}, headers=owner)
    assert legacy.status_code == 404
    r = client.post(f"{API}/admin/membership-requests/{rid}/approve", json={}, headers=owner)
    assert r.status_code == 400


# SEC-10 legacy registration flow
def test_registration_cannot_be_repriced_after_payment_requested(client, db_session):
    _coupon(db_session)
    cust = _customer(client, db_session)
    reg = client.post(f"{API}/registrations", json={"plan_id": _plan_id(db_session), "coupon_code": "SAVE10"}, headers=cust).json()
    r = client.post(f"{API}/payments/offline-request", json={"registration_id": reg["id"], "payment_method": "CASH_AT_GYM"}, headers=cust)
    assert r.status_code == 200, r.text
    r = client.put(f"{API}/registrations/{reg['id']}/details", json={"clear_coupon": True}, headers=cust)
    assert r.status_code == 409


def test_cancelled_registration_payment_cannot_activate(client, db_session):
    cust = _customer(client, db_session)
    reg = client.post(f"{API}/registrations", json={"plan_id": _plan_id(db_session)}, headers=cust).json()
    pay = client.post(f"{API}/payments/offline-request", json={"registration_id": reg["id"], "payment_method": "CASH_AT_GYM"}, headers=cust).json()
    assert client.post(f"{API}/registrations/{reg['id']}/cancel", headers=cust).status_code == 200
    r = client.post(f"{API}/admin/payments/{pay['id']}/confirm-offline", json={"offline_reference": "CASH-1"}, headers=_owner(client))
    assert r.status_code == 400
    assert db_session.scalar(select(Membership)) is None


# SEC-11 membership state machine
def test_cancelled_membership_cannot_be_resurrected(client, db_session):
    owner = _owner(client)
    rid = _to_submitted(client, db_session, _customer(client, db_session), owner, "UTR-STATE-1")
    assert _approve(client, rid, owner).status_code == 200
    mid = db_session.scalar(select(Membership)).id
    assert client.post(f"{API}/admin/memberships/{mid}/cancel", json={}, headers=owner).status_code == 200
    assert client.post(f"{API}/admin/memberships/{mid}/suspend", json={}, headers=owner).status_code == 400


# SEC-12 internal notes are not exposed to members
def test_member_does_not_receive_internal_notes(client, db_session):
    owner = _owner(client)
    cust = _customer(client, db_session)
    rid = _to_submitted(client, db_session, cust, owner, "UTR-NOTE-1")
    r = client.post(
        f"{API}/admin/membership-requests/{rid}/approve",
        json={"verified_in_bank": True, "admin_notes": "SECRET-INTERNAL"},
        headers=owner,
    )
    assert r.status_code == 200
    for path in (f"/membership-requests/{rid}", "/membership-requests/me", "/customers/me/payments",
                 "/payments/history", "/customers/me/memberships", "/customers/me/access-status"):
        body = client.get(API + path, headers=cust).text
        assert "SECRET-INTERNAL" not in body and "owner@test.gym" not in body, path
    assert "SECRET-INTERNAL" in client.get(f"{API}/admin/membership-requests/{rid}", headers=owner).text


# SEC-13 upload abuse
def test_rejected_proof_upload_leaves_no_file(client, db_session):
    cust = _customer(client, db_session)
    rid = _request(client, db_session, cust)
    with patch("app.api.v1.membership_requests.save_validated_image") as save:
        r = client.post(f"{API}/membership-requests/{rid}/submit-proof",
                        files={"screenshot": ("a.png", BytesIO(PNG), "image/png")}, headers=cust)
    assert r.status_code == 400
    save.assert_not_called()


def test_oversized_request_body_is_rejected(client, db_session):
    r = client.post(f"{API}/auth/login", content=b"x" * (7 * 1024 * 1024), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_oversized_chunked_body_is_rejected(client, db_session):
    def chunks():
        for _ in range(8):
            yield b"x" * (1024 * 1024)

    r = client.post(f"{API}/auth/login", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


# SEC-14 refresh token confidentiality and rotation
def test_refresh_token_never_returned_in_body(client, db_session):
    r = client.post(f"{API}/auth/login", json={"identifier": "owner@test.gym", "password": "OwnerPass@123"})
    assert r.json().get("refresh_token") is None
    assert r.cookies.get("refresh_token")
    r2 = client.post(f"{API}/auth/refresh", headers={"Origin": "http://localhost:5173"})
    assert r2.status_code == 200 and r2.json().get("refresh_token") is None


# SEC-15 TOTP replay and challenge invalidation
def _enrol(client, headers):
    secret = client.post(f"{API}/auth/2fa/enroll", json={}, headers=headers).json()["secret"]
    r = client.post(f"{API}/auth/2fa/enable", json={"code": generate_totp_code(secret)}, headers=headers)
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


def _challenge(client):
    return client.post(f"{API}/auth/login", json={"identifier": "owner@test.gym", "password": "OwnerPass@123"}).json()["challenge_token"]


def test_totp_code_cannot_be_replayed(client, db_session):
    import time

    secret, _ = _enrol(client, _owner(client))
    nxt = generate_totp_code(secret, for_time=int(time.time()) + 30)
    ok = client.post(f"{API}/auth/2fa/verify", json={"challenge_token": _challenge(client), "code": nxt})
    assert ok.status_code == 200, ok.text
    again = client.post(f"{API}/auth/2fa/verify", json={"challenge_token": _challenge(client), "code": nxt})
    assert again.status_code == 401


def test_challenge_dies_when_sessions_are_revoked(client, db_session):
    _, codes = _enrol(client, _owner(client))
    challenge = _challenge(client)
    owner = db_session.scalar(select(User).where(User.role == UserRole.OWNER))
    owner.token_version += 1
    db_session.commit()
    r = client.post(f"{API}/auth/2fa/verify", json={"challenge_token": challenge, "code": codes[0]})
    assert r.status_code == 401


# SEC-16 2FA requirement cannot be skipped by refreshing or accepting an invite
def test_refresh_refused_when_owner_still_needs_2fa(client, db_session, monkeypatch):
    _owner(client)
    monkeypatch.setattr(get_settings(), "ENFORCE_OWNER_2FA", True)
    r = client.post(f"{API}/auth/refresh", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 401


def test_invited_staff_must_enrol_when_staff_2fa_required(client, db_session, monkeypatch):
    owner = _owner(client)
    inv = client.post(f"{API}/admin/staff/invitations", json={"full_name": "New Staff", "email": "new@test.gym"}, headers=owner)
    assert inv.status_code == 201, inv.text
    from app.models.entities import StaffInvitation
    from app.core.security import hash_token

    row = db_session.scalar(select(StaffInvitation))
    row.invitation_token_hash = hash_token("t" * 32)
    db_session.commit()
    monkeypatch.setattr(get_settings(), "REQUIRE_STAFF_2FA", True)
    r = client.post(f"{API}/auth/invitations/accept", json={"token": "t" * 32, "password": "Invited@1234", "phone": "9222222222"})
    assert r.status_code == 201, r.text
    assert r.json()["access_token"] is None and r.json()["enrollment_required"] is True


# SEC-17 password reset tokens die with a password change
def test_password_change_invalidates_reset_links(client, db_session):
    cust = _customer(client, db_session)
    from app.core.security import hash_token
    from app.models.entities import PasswordResetToken

    u = db_session.scalar(select(User).where(User.email == "cust1@test.gym"))
    db_session.add(PasswordResetToken(user_id=u.id, token_hash=hash_token("r" * 32), expires_at=utcnow() + timedelta(minutes=30)))
    db_session.commit()
    r = client.post(f"{API}/auth/change-password", json={"current_password": "CustPass@123", "new_password": "Changed@1234"}, headers=cust)
    assert r.status_code == 200
    r = client.post(f"{API}/auth/password-reset/confirm", json={"token": "r" * 32, "new_password": "Attacker@123"})
    assert r.status_code == 400


# SEC-18 per-account login throttle independent of IP
def test_password_guessing_limited_per_account(client, db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_COUNT", 1)
    codes = []
    for i in range(14):
        codes.append(client.post(f"{API}/auth/login", json={"identifier": "ghost@test.gym", "password": "x"},
                                 headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code)
    assert codes[-1] == 429


# SEC-19 SMTP certificate verification
def test_smtp_starttls_verifies_certificates(monkeypatch):
    import ssl

    from app.services import notification_service as ns

    cfg = get_settings()
    monkeypatch.setattr(cfg, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(cfg, "SMTP_PORT", 587)
    with patch.object(ns.smtplib, "SMTP") as smtp:
        assert ns.send_email_sync("a@b.co", "s", "b")
    ctx = smtp.return_value.__enter__.return_value.starttls.call_args.kwargs["context"]
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
