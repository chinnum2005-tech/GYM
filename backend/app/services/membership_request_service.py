"""Domain service for controlled Membership Request → Approval → Payment Link → Confirmation → Activation."""

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.events import event_broker
from app.core.security import utcnow
from app.models.entities import (
    Coupon,
    CouponRedemption,
    Membership,
    MembershipHistory,
    MembershipRequest,
    Payment,
    PaymentLink,
    PaymentTransaction,
    User,
)
from app.models.enums import (
    MembershipRequestStatus,
    MembershipStatus,
    NotificationType,
    PaymentConfirmationStatus,
    PaymentLinkStatus,
    PaymentMethod,
    PaymentStatus,
    RenewalPolicy,
    UserRole,
)
from app.schemas.requests import (
    MembershipRequestResponse,
    PaymentLinkResponse,
    RequestPaymentSummary,
)
from app.services.audit import record_audit_log
from app.services.membership_service import generate_code, generate_qr_token
from app.services.notification_service import create_notification, send_email_sync
from app.services.pricing import ensure_utc, get_or_create_settings, money

logger = logging.getLogger(__name__)
settings = get_settings()

RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


def _to_paise(amount: Decimal) -> int:
    return int((money(amount) * Decimal("100")).to_integral_value())


def _user_display_name(u: User | None) -> str | None:
    if u is None:
        return None
    if u.admin_profile:
        return u.admin_profile.full_name
    if u.customer_profile:
        return u.customer_profile.full_name
    return u.email


def serialize_payment_link(pl: PaymentLink) -> PaymentLinkResponse:
    return PaymentLinkResponse(
        id=pl.id,
        membership_request_id=pl.membership_request_id,
        gateway_link_id=pl.gateway_link_id,
        payment_url=pl.payment_url,
        amount=money(pl.amount),
        currency=pl.currency,
        status=pl.status,
        created_by_name=_user_display_name(pl.created_by),
        sent_at=pl.sent_at,
        expires_at=pl.expires_at,
        cancelled_at=pl.cancelled_at,
        notes=pl.notes,
        created_at=pl.created_at,
    )


def serialize_membership_request(req: MembershipRequest) -> MembershipRequestResponse:
    cust = req.customer
    cust_name = cust.customer_profile.full_name if (cust and cust.customer_profile) else (cust.email if cust else "—")
    links = [serialize_payment_link(pl) for pl in (req.payment_links or [])]
    active_link = next(
        (l for l in links if l.status in (PaymentLinkStatus.CREATED, PaymentLinkStatus.SENT)),
        None,
    )
    payments = [
        RequestPaymentSummary(
            id=p.id,
            receipt_number=p.receipt_number,
            amount=money(p.amount),
            payment_method=p.payment_method,
            status=p.status,
            confirmation_status=p.confirmation_status,
            gateway_payment_id=p.gateway_payment_id,
            offline_reference=p.offline_reference,
            verified_at=p.verified_at,
            confirmed_at=p.confirmed_at,
            confirmed_by_name=_user_display_name(p.confirmed_by),
            paid_at=p.paid_at,
            created_at=p.created_at,
        )
        for p in sorted(req.payments or [], key=lambda x: x.created_at, reverse=True)
    ]
    return MembershipRequestResponse(
        id=req.id,
        request_number=req.request_number,
        customer_id=req.customer_id,
        customer_name=cust_name,
        customer_email=cust.email if cust else "",
        customer_phone=cust.phone if cust else "",
        plan_id=req.plan_id,
        plan_name_snapshot=req.plan_name_snapshot,
        duration_days_snapshot=req.duration_days_snapshot,
        plan_price_snapshot=money(req.plan_price_snapshot),
        discount_snapshot=money(req.discount_snapshot),
        tax_rate_snapshot=money(req.tax_rate_snapshot),
        tax_amount_snapshot=money(req.tax_amount_snapshot),
        final_amount=money(req.final_amount),
        coupon_code_snapshot=req.coupon_code_snapshot,
        status=req.status,
        assigned_staff_id=req.assigned_staff_id,
        assigned_staff_name=_user_display_name(req.assigned_staff),
        reviewed_by_name=_user_display_name(req.reviewed_by),
        reviewed_at=req.reviewed_at,
        rejection_reason=req.rejection_reason,
        notes=req.notes,
        active_payment_link=active_link,
        payment_links=links,
        payments=payments,
        activated_membership_number=req.membership.membership_number if req.membership else None,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _notify_admins(db: Session, *, title: str, message: str, metadata: dict) -> None:
    admins = db.scalars(
        select(User).where(User.role.in_([UserRole.OWNER, UserRole.STAFF]), User.is_active.is_(True))
    ).all()
    for admin in admins:
        create_notification(
            db,
            user_id=admin.id,
            title=title,
            message=message,
            notification_type=NotificationType.SYSTEM,
            metadata=metadata,
        )


def _lock_request(db: Session, request_id: UUID) -> MembershipRequest | None:
    stmt = select(MembershipRequest).where(MembershipRequest.id == request_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def generate_razorpay_payment_link(
    db: Session,
    *,
    req: MembershipRequest,
    actor: User,
    expires_hours: int = 72,
    notes: str | None = None,
    send_email: bool = True,
    ip_address: str | None = None,
) -> PaymentLink:
    if not settings.razorpay_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Razorpay is not configured on the server. Set RAZORPAY_KEY_ID and "
                "RAZORPAY_KEY_SECRET in backend/.env to issue online payment links."
            ),
        )

    locked = _lock_request(db, req.id) or req
    if locked.status not in (
        MembershipRequestStatus.APPROVED,
        MembershipRequestStatus.PAYMENT_LINK_SENT,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Payment links can only be created for APPROVED requests (current: {locked.status.value}).",
        )

    # Prevent multiple unintended active payment links for the same request
    existing_active = db.scalar(
        select(PaymentLink).where(
            PaymentLink.membership_request_id == locked.id,
            PaymentLink.status.in_([PaymentLinkStatus.CREATED, PaymentLinkStatus.SENT]),
        )
    )
    if existing_active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active payment link already exists for this request. Cancel it before generating a replacement link.",
        )

    amount_paise = _to_paise(locked.final_amount)
    if amount_paise <= 0:
        raise HTTPException(status_code=400, detail="Approved amount must be greater than zero.")

    expires_at = utcnow() + timedelta(hours=expires_hours)
    customer = locked.customer
    cust_name = customer.customer_profile.full_name if (customer and customer.customer_profile) else customer.email

    payload = {
        "amount": amount_paise,
        "currency": "INR",
        "accept_partial": False,
        "reference_id": f"{locked.request_number}-{generate_code('LNK')[-6:]}",
        "description": f"{locked.plan_name_snapshot} Membership ({locked.request_number})",
        "customer": {
            "name": cust_name,
            "email": customer.email,
            "contact": customer.phone,
        },
        "notify": {"sms": False, "email": False},  # We control email sending explicitly
        "reminder_enable": False,
        "expire_by": int(expires_at.timestamp()),
        "notes": {
            "membership_request_id": str(locked.id),
            "request_number": locked.request_number,
            "customer_id": str(locked.customer_id),
        },
        "callback_url": f"{settings.FRONTEND_BASE_URL.rstrip('/')}/application-status",
        "callback_method": "get",
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{RAZORPAY_API_BASE}/payment_links",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json=payload,
            )
    except httpx.HTTPError as exc:
        logger.exception("Razorpay payment link creation connection failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Razorpay Payment Links API. Please retry.",
        ) from exc

    if resp.status_code not in (200, 201):
        logger.error("Razorpay payment link failed: %s %s", resp.status_code, resp.text)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Razorpay declined payment link creation. Verify credentials and request details.",
        )

    rzp_link = resp.json()
    short_url = rzp_link.get("short_url")
    link_id = rzp_link.get("id")
    if not short_url or not link_id:
        raise HTTPException(status_code=502, detail="Unexpected response from Razorpay Payment Links API.")

    now = utcnow()
    pl = PaymentLink(
        membership_request_id=locked.id,
        gateway_link_id=link_id,
        payment_url=short_url,
        amount=money(locked.final_amount),
        currency="INR",
        status=PaymentLinkStatus.SENT if send_email else PaymentLinkStatus.CREATED,
        created_by_id=actor.id,
        sent_at=now if send_email else None,
        expires_at=expires_at,
        notes=notes,
    )
    db.add(pl)
    db.flush()

    prev_status = locked.status.value
    locked.status = MembershipRequestStatus.PAYMENT_LINK_SENT if send_email else locked.status

    if send_email:
        create_notification(
            db,
            user_id=locked.customer_id,
            title="Payment Link Ready",
            message=(
                f"Your {locked.plan_name_snapshot} membership request ({locked.request_number}) is approved! "
                f"Please complete payment of ₹{locked.final_amount} using your secure Razorpay link: {short_url}. "
                f"Note: membership activates after final admin confirmation."
            ),
            notification_type=NotificationType.PAYMENT,
            metadata={"request_id": str(locked.id), "payment_url": short_url},
            email_to=customer.email,
        )

    record_audit_log(
        db,
        actor=actor,
        action="GENERATE_PAYMENT_LINK",
        entity_type="PaymentLink",
        entity_id=pl.id,
        previous_value={"request_status": prev_status},
        new_value={
            "request_number": locked.request_number,
            "gateway_link_id": link_id,
            "amount": str(pl.amount),
            "sent_email": send_email,
        },
        ip_address=ip_address,
    )

    db.commit()
    db.refresh(pl)
    event_broker.publish("membership_request_updated", {"request_id": str(locked.id), "status": locked.status.value})
    return pl


def verify_payment_link_against_razorpay(db: Session, pl: PaymentLink) -> dict | None:
    """Independently verify payment link status directly with Razorpay API."""
    if not settings.razorpay_enabled or not pl.gateway_link_id:
        return None
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(
                f"{RAZORPAY_API_BASE}/payment_links/{pl.gateway_link_id}",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            )
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        logger.exception("Failed to verify payment link %s with Razorpay", pl.gateway_link_id)
    return None


def cancel_payment_link(
    db: Session,
    *,
    pl: PaymentLink,
    actor: User,
    ip_address: str | None = None,
) -> PaymentLink:
    if pl.status in (PaymentLinkStatus.PAID, PaymentLinkStatus.CANCELLED):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot cancel a payment link with status {pl.status.value}.",
        )

    if settings.razorpay_enabled and pl.gateway_link_id:
        try:
            with httpx.Client(timeout=10.0) as client:
                client.post(
                    f"{RAZORPAY_API_BASE}/payment_links/{pl.gateway_link_id}/cancel",
                    auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                )
        except httpx.HTTPError:
            logger.warning("Could not cancel link %s on Razorpay; cancelling locally", pl.gateway_link_id)

    prev = pl.status.value
    pl.status = PaymentLinkStatus.CANCELLED
    pl.cancelled_at = utcnow()
    req = pl.membership_request
    if req and req.status == MembershipRequestStatus.PAYMENT_LINK_SENT:
        req.status = MembershipRequestStatus.APPROVED

    record_audit_log(
        db,
        actor=actor,
        action="CANCEL_PAYMENT_LINK",
        entity_type="PaymentLink",
        entity_id=pl.id,
        previous_value={"status": prev},
        new_value={"status": pl.status.value, "request_number": req.request_number if req else None},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(pl)
    event_broker.publish("membership_request_updated", {"request_id": str(pl.membership_request_id)})
    return pl


def record_verified_payment_for_request_link(
    db: Session,
    *,
    pl: PaymentLink,
    gateway_payment_id: str,
    captured_amount_paise: int | None,
    raw_payload: dict,
    dedup_key: str,
) -> dict:
    """Record a Razorpay-verified payment link payment WITHOUT auto-activating membership."""
    expected_paise = _to_paise(pl.amount)
    if captured_amount_paise is not None and int(captured_amount_paise) != expected_paise:
        logger.error(
            "Payment link amount mismatch for %s: got %s expected %s",
            pl.gateway_link_id,
            captured_amount_paise,
            expected_paise,
        )
        return {"status": "rejected", "reason": "amount_mismatch"}

    req = _lock_request(db, pl.membership_request_id)
    if req is None:
        return {"status": "ignored", "reason": "request_not_found"}

    existing_payment = db.scalar(
        select(Payment).where(Payment.gateway_payment_id == gateway_payment_id)
    )
    now = utcnow()
    if existing_payment is None:
        payment = Payment(
            receipt_number=generate_code("RCP"),
            membership_request_id=req.id,
            payment_link_id=pl.id,
            user_id=req.customer_id,
            amount=money(pl.amount),
            currency=pl.currency,
            payment_method=PaymentMethod.RAZORPAY,
            status=PaymentStatus.SUCCESS,
            gateway_payment_id=gateway_payment_id,
            verified_at=now,
            paid_at=now,
            confirmation_status=PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION,
        )
        db.add(payment)
        db.flush()
    else:
        payment = existing_payment
        if payment.verified_at is None:
            payment.verified_at = now
        if payment.confirmation_status == PaymentConfirmationStatus.NONE:
            payment.confirmation_status = PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION

    pl.status = PaymentLinkStatus.PAID
    if req.status not in (
        MembershipRequestStatus.ACTIVATED,
        MembershipRequestStatus.CANCELLED,
        MembershipRequestStatus.REJECTED,
    ):
        req.status = MembershipRequestStatus.PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION

    try:
        db.add(
            PaymentTransaction(
                payment_id=payment.id,
                event_type="WEBHOOK:payment_link.paid",
                gateway_event_id=dedup_key,
                gateway_payment_id=gateway_payment_id,
                status=PaymentStatus.SUCCESS.value,
                amount=payment.amount,
                raw_payload=raw_payload,
            )
        )
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate_ignored", "event_id": dedup_key}

    _notify_admins(
        db,
        title="Payment Received — Confirmation Required",
        message=(
            f"Verified Razorpay payment of ₹{payment.amount} received for request "
            f"{req.request_number} ({req.plan_name_snapshot}). Confirm to activate membership."
        ),
        metadata={"request_id": str(req.id), "payment_id": str(payment.id)},
    )
    create_notification(
        db,
        user_id=req.customer_id,
        title="Payment Received — Awaiting Admin Confirmation",
        message=(
            f"We received your verified payment of ₹{payment.amount} for {req.request_number}. "
            f"Your membership will activate once our admin confirms it."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"request_id": str(req.id)},
        email_to=req.customer.email if req.customer else None,
    )

    db.commit()
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "request_id": str(req.id)})
    event_broker.publish("membership_request_updated", {"request_id": str(req.id), "status": req.status.value})
    return {"status": "processed", "event": "payment_link.paid"}


def confirm_request_payment_and_activate(
    db: Session,
    *,
    req: MembershipRequest,
    actor: User,
    payment_id: UUID | None = None,
    offline_reference: str | None = None,
    payment_method: PaymentMethod | None = None,
    internal_notes: str | None = None,
    ip_address: str | None = None,
) -> tuple[MembershipRequest, Membership, Payment]:
    """Atomic final admin confirmation + membership activation.

    Security invariant: online Razorpay payments MUST already be independently
    verified (verified_at IS NOT NULL). Admin confirmation can NEVER mark an
    unverified online payment as successful.
    """
    locked = _lock_request(db, req.id) or req
    if locked.status == MembershipRequestStatus.ACTIVATED and locked.membership is not None:
        existing_p = db.scalar(
            select(Payment)
            .where(Payment.membership_request_id == locked.id)
            .order_by(Payment.created_at.desc())
        )
        return locked, locked.membership, existing_p

    if locked.status in (MembershipRequestStatus.REJECTED, MembershipRequestStatus.CANCELLED):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot activate a {locked.status.value.lower()} request.",
        )

    payment: Payment | None = None
    if payment_id is not None:
        payment = db.get(Payment, payment_id)
        if payment is None or payment.membership_request_id != locked.id:
            raise HTTPException(status_code=404, detail="Payment record not found for this request.")
    else:
        payment = db.scalar(
            select(Payment)
            .where(Payment.membership_request_id == locked.id)
            .order_by(Payment.created_at.desc())
        )

    if payment is not None and payment.payment_method == PaymentMethod.RAZORPAY:
        if payment.status != PaymentStatus.SUCCESS or payment.verified_at is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Online Razorpay payment has not been independently verified yet. Cannot confirm.",
            )
    elif payment is None:
        # Try independent server-side Razorpay verification if a payment link exists
        active_link = db.scalar(
            select(PaymentLink)
            .where(
                PaymentLink.membership_request_id == locked.id,
                PaymentLink.status.in_([PaymentLinkStatus.SENT, PaymentLinkStatus.PAID]),
            )
            .order_by(PaymentLink.created_at.desc())
        )
        if active_link and active_link.gateway_link_id and settings.razorpay_enabled:
            rzp_data = verify_payment_link_against_razorpay(db, active_link)
            if rzp_data and rzp_data.get("status") == "paid":
                payments_list = rzp_data.get("payments") or []
                rzp_pid = payments_list[0].get("payment_id") if payments_list else f"plink:{active_link.gateway_link_id}"
                now = utcnow()
                payment = Payment(
                    receipt_number=generate_code("RCP"),
                    membership_request_id=locked.id,
                    payment_link_id=active_link.id,
                    user_id=locked.customer_id,
                    amount=money(active_link.amount),
                    currency=active_link.currency,
                    payment_method=PaymentMethod.RAZORPAY,
                    status=PaymentStatus.SUCCESS,
                    gateway_payment_id=rzp_pid,
                    verified_at=now,
                    paid_at=now,
                    confirmation_status=PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION,
                )
                active_link.status = PaymentLinkStatus.PAID
                db.add(payment)
                db.flush()

    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "No verified payment found for this request. Wait for verified Razorpay payment "
                "or record a verified offline Cash/UPI reference first."
            ),
        )

    if payment.payment_method in (PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM):
        ref = offline_reference or payment.offline_reference
        if not ref or not ref.strip():
            raise HTTPException(status_code=400, detail="Offline payment reference is required.")
        payment.offline_reference = ref.strip()
        payment.status = PaymentStatus.SUCCESS
        payment.verified_at = payment.verified_at or utcnow()
        payment.paid_at = payment.paid_at or utcnow()

    now = utcnow()
    prev_req_status = locked.status.value
    payment.confirmation_status = PaymentConfirmationStatus.CONFIRMED
    payment.confirmed_by_id = actor.id
    payment.confirmed_at = now
    if internal_notes:
        payment.internal_notes = internal_notes.strip()

    # Calculate start & end dates honoring gym renewal policy
    gs = get_or_create_settings(db)
    start_date = now
    if gs.renewal_policy == RenewalPolicy.STACK_AFTER_EXPIRY:
        latest_active = db.scalar(
            select(Membership)
            .where(
                Membership.user_id == locked.customer_id,
                Membership.status == MembershipStatus.ACTIVE,
                Membership.end_date > now,
            )
            .order_by(Membership.end_date.desc())
        )
        if latest_active is not None:
            start_date = ensure_utc(latest_active.end_date)

    end_date = start_date + timedelta(days=locked.duration_days_snapshot)

    membership = Membership(
        membership_number=generate_code("AIG"),
        qr_code_token=generate_qr_token(),
        user_id=locked.customer_id,
        plan_id=locked.plan_id,
        source_request_id=locked.id,
        activated_by_id=actor.id,
        activated_at=now,
        plan_name_snapshot=locked.plan_name_snapshot,
        duration_days_snapshot=locked.duration_days_snapshot,
        price_paid=locked.final_amount,
        original_price_snapshot=locked.plan_price_snapshot,
        discount_snapshot=locked.discount_snapshot,
        start_date=start_date,
        end_date=end_date,
        status=MembershipStatus.ACTIVE,
    )
    try:
        with db.begin_nested():
            db.add(membership)
            db.flush()
    except IntegrityError:
        membership = db.scalar(select(Membership).where(Membership.source_request_id == locked.id))
        if membership is None:
            raise

    payment.membership_id = membership.id
    locked.status = MembershipRequestStatus.ACTIVATED

    # Idempotent coupon redemption
    if locked.coupon_id is not None:
        coupon = db.get(Coupon, locked.coupon_id)
        if coupon is not None:
            coupon.used_count += 1

    db.add(
        MembershipHistory(
            membership_id=membership.id,
            previous_status=MembershipStatus.PENDING.value,
            new_status=MembershipStatus.ACTIVE.value,
            action="ADMIN_CONFIRMED_AND_ACTIVATED",
            note=f"Confirmed by {actor.email} for request {locked.request_number}.",
            performed_by_id=actor.id,
        )
    )

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="ADMIN_CONFIRMED",
            gateway_payment_id=payment.gateway_payment_id,
            status=PaymentStatus.SUCCESS.value,
            amount=payment.amount,
            raw_payload={
                "confirmed_by": actor.email,
                "request_number": locked.request_number,
                "membership_number": membership.membership_number,
            },
        )
    )

    record_audit_log(
        db,
        actor=actor,
        action="CONFIRM_PAYMENT_AND_ACTIVATE",
        entity_type="MembershipRequest",
        entity_id=locked.id,
        previous_value={"status": prev_req_status},
        new_value={
            "status": locked.status.value,
            "payment_id": str(payment.id),
            "receipt_number": payment.receipt_number,
            "membership_number": membership.membership_number,
            "amount": str(payment.amount),
        },
        ip_address=ip_address,
    )

    create_notification(
        db,
        user_id=locked.customer_id,
        title="Membership Activated!",
        message=(
            f"Your {locked.plan_name_snapshot} membership ({membership.membership_number}) is now ACTIVE "
            f"from {start_date.strftime('%d %b %Y')} to {end_date.strftime('%d %b %Y')}. "
            f"You now have full access to your Member Dashboard and digital card."
        ),
        notification_type=NotificationType.MEMBERSHIP,
        metadata={
            "request_id": str(locked.id),
            "membership_id": str(membership.id),
            "membership_number": membership.membership_number,
        },
        email_to=locked.customer.email if locked.customer else None,
    )

    db.commit()
    db.refresh(locked)
    db.refresh(membership)
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": "CONFIRMED"})
    event_broker.publish("membership_updated", {"user_id": str(locked.customer_id), "membership_id": str(membership.id)})
    event_broker.publish("membership_request_updated", {"request_id": str(locked.id), "status": "ACTIVATED"})
    return locked, membership, payment
