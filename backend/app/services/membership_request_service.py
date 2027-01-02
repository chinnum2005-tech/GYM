"""Manual UPI QR-code payment workflow service for MD Fitness.

Strict 7-status lifecycle:
  REQUESTED -> QR_SENT -> PAYMENT_SUBMITTED -> UNDER_REVIEW -> APPROVED
                                                           --> REJECTED
  (CANCELLED from non-approved states)

ONLY Owner/authorized-staff approval after actual bank/UPI verification activates membership.
Uploading a screenshot NEVER automatically activates membership.
"""

from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events import event_broker
from app.core.security import get_user_permissions, utcnow
from app.models.entities import (
    Coupon,
    CouponRedemption,
    Membership,
    MembershipHistory,
    MembershipRequest,
    Payment,
    PaymentTransaction,
    User,
)
from app.models.enums import (
    MembershipRequestStatus,
    MembershipStatus,
    NotificationType,
    PaymentConfirmationStatus,
    PaymentMethod,
    PaymentStatus,
    RenewalPolicy,
    UserRole,
)
from app.schemas.requests import (
    MembershipRequestResponse,
    RequestPaymentSummary,
)
from app.services.audit import record_audit_log
from app.services.membership_service import generate_code, generate_qr_token
from app.services.payment_service import ensure_reference_unused
from app.services.notification_service import create_notification
from app.services.pricing import ensure_utc, get_or_create_settings, money


def _user_display_name(u: User | None) -> str | None:
    if u is None:
        return None
    if u.admin_profile:
        return u.admin_profile.full_name
    if u.customer_profile:
        return u.customer_profile.full_name
    return u.email


def _lock_request(db: Session, request_id: UUID) -> MembershipRequest | None:
    stmt = select(MembershipRequest).where(MembershipRequest.id == request_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        # populate_existing: without it the session keeps the pre-lock copy and misses
        # whatever the transaction we waited for has just committed.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def serialize_membership_request(
    req: MembershipRequest, db: Session | None = None, *, for_member: bool = False
) -> MembershipRequestResponse:
    cust = req.customer
    cust_name = (
        cust.customer_profile.full_name
        if (cust and cust.customer_profile)
        else (cust.email if cust else "—")
    )
    upi_instructions = None
    if db is not None:
        gs = get_or_create_settings(db)
        upi_instructions = gs.upi_instructions

    payments = [
        RequestPaymentSummary(
            id=p.id,
            receipt_number=p.receipt_number,
            amount=money(p.amount),
            payment_method=p.payment_method,
            status=p.status,
            confirmation_status=p.confirmation_status,
            gateway_payment_id=None,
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
        admission_fee_snapshot=money(getattr(req, "admission_fee_snapshot", Decimal("0.00"))),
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
        qr_sent_at=req.qr_sent_at,
        qr_sent_by_name=_user_display_name(req.qr_sent_by),
        has_qr_code=bool(req.qr_snapshot_path),
        upi_id=req.upi_id_snapshot,
        upi_payee_name=req.upi_payee_snapshot,
        upi_instructions=upi_instructions,
        payment_reference=req.payment_reference,
        has_screenshot=bool(req.screenshot_path),
        proof_submitted_at=req.proof_submitted_at,
        proof_notes=req.proof_notes,
        admin_notes=None if for_member else req.admin_notes,
        approved_by_name=_user_display_name(req.approved_by),
        approved_at=req.approved_at,
        payments=payments,
        activated_membership_number=req.membership.membership_number if req.membership else None,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _notify_admins(
    db: Session,
    *,
    title: str,
    message: str,
    metadata: dict | None = None,
) -> None:
    admins = db.scalars(
        select(User).where(
            User.role.in_([UserRole.OWNER, UserRole.STAFF]),
            User.is_active.is_(True),
        )
    ).all()
    payment_perms = {"view_membership_requests", "view_payments", "confirm_payments"}
    for admin in admins:
        if admin.role != UserRole.OWNER and not payment_perms & set(get_user_permissions(db, admin)):
            continue
        create_notification(
            db,
            user_id=admin.id,
            title=title,
            message=message,
            notification_type=NotificationType.PAYMENT,
            metadata=metadata or {},
        )


def send_upi_qr_for_request(
    db: Session,
    *,
    req: MembershipRequest,
    actor: User,
    admin_notes: str | None = None,
    send_email: bool = True,
    ip_address: str | None = None,
) -> MembershipRequest:
    req = _lock_request(db, req.id) or req
    if req.status == MembershipRequestStatus.REJECTED:
        other_open = db.scalar(
            select(MembershipRequest.id).where(
                MembershipRequest.customer_id == req.customer_id,
                MembershipRequest.id != req.id,
                MembershipRequest.status.in_(
                    [
                        MembershipRequestStatus.REQUESTED,
                        MembershipRequestStatus.QR_SENT,
                        MembershipRequestStatus.PAYMENT_SUBMITTED,
                        MembershipRequestStatus.UNDER_REVIEW,
                    ]
                ),
            )
        )
        if other_open:
            raise HTTPException(status_code=409, detail="This member already has another open payment request.")
    if req.status not in (
        MembershipRequestStatus.REQUESTED,
        MembershipRequestStatus.QR_SENT,
        MembershipRequestStatus.REJECTED,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot send QR code for request in status {req.status.value}.",
        )

    gs = get_or_create_settings(db)
    if not gs.upi_qr_image_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Upload the gym owner's UPI QR code in Gym Settings or Payments before sending it to members.",
        )

    prev = req.status.value
    now = utcnow()
    req.status = MembershipRequestStatus.QR_SENT
    req.qr_sent_at = now
    req.qr_sent_by_id = actor.id
    req.qr_snapshot_path = gs.upi_qr_image_path
    req.upi_id_snapshot = gs.upi_id
    req.upi_payee_snapshot = gs.upi_payee_name or gs.gym_name
    req.reviewed_by_id = actor.id
    req.reviewed_at = now
    req.rejection_reason = None
    if admin_notes is not None:
        req.admin_notes = admin_notes.strip() or None

    create_notification(
        db,
        user_id=req.customer_id,
        title="UPI QR Code Ready for Payment",
        message=(
            f"MD Fitness has shared the UPI QR code for your request {req.request_number} "
            f"(₹{money(req.final_amount)} for {req.plan_name_snapshot}). "
            f"Open your Payment Status page to scan, pay directly via UPI, and upload your screenshot or UTR reference."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"request_id": str(req.id), "request_number": req.request_number},
        email_to=(req.customer.email if (send_email and req.customer) else None),
    )
    record_audit_log(
        db,
        actor=actor,
        action="SEND_UPI_QR",
        entity_type="MembershipRequest",
        entity_id=req.id,
        previous_value={"status": prev},
        new_value={
            "status": req.status.value,
            "request_number": req.request_number,
            "upi_id": req.upi_id_snapshot,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(req)
    event_broker.publish("membership_request_updated", {"request_id": str(req.id), "status": req.status.value})
    event_broker.publish("dashboard_updated", {"reason": "qr_sent"})
    return req


def submit_payment_proof(
    db: Session,
    *,
    req: MembershipRequest,
    customer: User,
    payment_reference: str | None,
    screenshot_path: str | None,
    screenshot_mime: str | None,
    proof_notes: str | None = None,
    ip_address: str | None = None,
) -> MembershipRequest:
    """Member submits screenshot and/or UTR reference. NEVER activates membership!"""
    if req.customer_id != customer.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    req = _lock_request(db, req.id) or req

    if req.status not in (
        MembershipRequestStatus.QR_SENT,
        MembershipRequestStatus.PAYMENT_SUBMITTED,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment proof can only be submitted after the owner shares the UPI QR code.",
        )

    cleaned_ref = (payment_reference or "").strip() or req.payment_reference
    final_shot = screenshot_path or req.screenshot_path
    final_mime = screenshot_mime or req.screenshot_mime

    if not cleaned_ref and not final_shot:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please upload a payment screenshot or enter your UPI transaction/UTR reference ID.",
        )
    if cleaned_ref and len(cleaned_ref) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction / UTR reference must be at least 4 characters.",
        )

    prev = req.status.value
    now = utcnow()
    req.payment_reference = cleaned_ref
    req.screenshot_path = final_shot
    req.screenshot_mime = final_mime
    req.proof_submitted_at = now
    if proof_notes is not None:
        req.proof_notes = proof_notes.strip() or None
    req.status = MembershipRequestStatus.PAYMENT_SUBMITTED

    # Create or update a PENDING payment record awaiting manual owner verification
    pending_pay = db.scalar(
        select(Payment).where(
            Payment.membership_request_id == req.id,
            Payment.status == PaymentStatus.PENDING,
        )
    )
    if pending_pay is None:
        pending_pay = Payment(
            receipt_number=generate_code("RCP"),
            membership_request_id=req.id,
            user_id=req.customer_id,
            amount=money(req.final_amount),
            currency="INR",
            payment_method=PaymentMethod.UPI_QR,
            status=PaymentStatus.PENDING,
            offline_reference=cleaned_ref,
            confirmation_status=PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION,
            internal_notes="Member submitted UPI proof. Awaiting manual bank verification.",
        )
        db.add(pending_pay)
        db.flush()
    else:
        pending_pay.offline_reference = cleaned_ref
        pending_pay.confirmation_status = PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION

    db.add(
        PaymentTransaction(
            payment_id=pending_pay.id,
            event_type="UPI_PROOF_SUBMITTED",
            status=PaymentStatus.PENDING.value,
            amount=pending_pay.amount,
            raw_payload={
                "payment_reference": cleaned_ref,
                "has_screenshot": bool(final_shot),
            },
        )
    )

    cust_name = customer.customer_profile.full_name if customer.customer_profile else customer.email
    _notify_admins(
        db,
        title="Payment Proof Submitted",
        message=(
            f"{cust_name} submitted UPI payment proof for {req.request_number} "
            f"(₹{money(req.final_amount)}). Verify in your bank/UPI app before approving."
        ),
        metadata={"request_id": str(req.id), "request_number": req.request_number},
    )
    record_audit_log(
        db,
        actor=customer,
        action="SUBMIT_PAYMENT_PROOF",
        entity_type="MembershipRequest",
        entity_id=req.id,
        previous_value={"status": prev},
        new_value={
            "status": req.status.value,
            "payment_reference": cleaned_ref,
            "has_screenshot": bool(final_shot),
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(req)
    event_broker.publish("membership_request_updated", {"request_id": str(req.id), "status": req.status.value})
    event_broker.publish("dashboard_updated", {"reason": "proof_submitted"})
    return req


def mark_request_under_review(
    db: Session,
    *,
    req: MembershipRequest,
    actor: User,
    admin_notes: str | None = None,
    ip_address: str | None = None,
) -> MembershipRequest:
    req = _lock_request(db, req.id) or req
    if req.status != MembershipRequestStatus.PAYMENT_SUBMITTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only PAYMENT_SUBMITTED requests can be marked UNDER_REVIEW (current: {req.status.value}).",
        )
    prev = req.status.value
    req.status = MembershipRequestStatus.UNDER_REVIEW
    req.reviewed_by_id = actor.id
    req.reviewed_at = utcnow()
    if admin_notes is not None:
        req.admin_notes = admin_notes.strip() or None
    record_audit_log(
        db,
        actor=actor,
        action="MARK_PAYMENT_UNDER_REVIEW",
        entity_type="MembershipRequest",
        entity_id=req.id,
        previous_value={"status": prev},
        new_value={"status": req.status.value},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(req)
    event_broker.publish("membership_request_updated", {"request_id": str(req.id), "status": req.status.value})
    return req


def approve_request_payment_and_activate(
    db: Session,
    *,
    req: MembershipRequest,
    actor: User,
    payment_reference: str | None = None,
    payment_method: PaymentMethod = PaymentMethod.UPI_QR,
    admin_notes: str | None = None,
    verified_in_bank: bool = False,
    ip_address: str | None = None,
) -> tuple[MembershipRequest, Membership, Payment]:
    """Atomic manual approval + membership activation.

    Strictly prevents duplicate approval and requires explicit owner/staff confirmation.
    """
    locked = _lock_request(db, req.id)
    if locked is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    req = locked

    if req.status == MembershipRequestStatus.APPROVED or req.membership is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This payment request has already been approved and activated.",
        )

    if req.status not in (
        MembershipRequestStatus.PAYMENT_SUBMITTED,
        MembershipRequestStatus.UNDER_REVIEW,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot approve request in status {req.status.value}. "
                "Member must submit payment proof first."
            ),
        )

    if not verified_in_bank:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please confirm you verified the actual transaction in your bank/UPI statement before approving.",
        )

    final_ref = (payment_reference or req.payment_reference or "").strip()
    if not final_ref:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A UPI transaction/UTR reference or receipt number is required to approve payment.",
        )

    now = utcnow()
    payment = db.scalar(
        select(Payment)
        .where(
            Payment.membership_request_id == req.id,
            Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.CREATED]),
        )
        .order_by(Payment.created_at.desc())
    )
    ensure_reference_unused(db, final_ref, payment.id if payment else None)
    if payment is None:
        payment = Payment(
            receipt_number=generate_code("RCP"),
            membership_request_id=req.id,
            user_id=req.customer_id,
            amount=money(req.final_amount),
            currency="INR",
            payment_method=payment_method,
            status=PaymentStatus.SUCCESS,
            offline_reference=final_ref,
            confirmation_status=PaymentConfirmationStatus.CONFIRMED,
            verified_at=now,
            confirmed_by_id=actor.id,
            confirmed_at=now,
            paid_at=now,
            internal_notes=admin_notes,
        )
        db.add(payment)
        db.flush()
    else:
        payment.status = PaymentStatus.SUCCESS
        payment.payment_method = payment_method
        payment.offline_reference = final_ref
        payment.confirmation_status = PaymentConfirmationStatus.CONFIRMED
        payment.verified_at = now
        payment.confirmed_by_id = actor.id
        payment.confirmed_at = now
        payment.paid_at = now
        if admin_notes is not None:
            payment.internal_notes = admin_notes.strip() or None

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="MANUAL_UPI_PAYMENT_APPROVED",
            status=PaymentStatus.SUCCESS.value,
            amount=payment.amount,
            raw_payload={
                "payment_reference": final_ref,
                "approved_by": str(actor.id),
                "verified_in_bank": True,
                "admin_notes": admin_notes,
            },
        )
    )

    # Calculate start/end dates following configured renewal policy
    gs = get_or_create_settings(db)
    start_date = now
    if gs.renewal_policy == RenewalPolicy.STACK_AFTER_EXPIRY:
        latest_active = db.scalar(
            select(Membership)
            .where(
                Membership.user_id == req.customer_id,
                Membership.status == MembershipStatus.ACTIVE,
                Membership.end_date > now,
            )
            .order_by(Membership.end_date.desc())
        )
        if latest_active is not None:
            start_date = ensure_utc(latest_active.end_date)
    end_date = start_date + timedelta(days=req.duration_days_snapshot)

    membership = Membership(
        membership_number=generate_code("MDF"),
        qr_code_token=generate_qr_token(),
        user_id=req.customer_id,
        plan_id=req.plan_id,
        registration_id=None,
        source_request_id=req.id,
        plan_name_snapshot=req.plan_name_snapshot,
        duration_days_snapshot=req.duration_days_snapshot,
        price_paid=money(req.final_amount),
        original_price_snapshot=money(req.plan_price_snapshot),
        discount_snapshot=money(req.discount_snapshot),
        start_date=start_date,
        end_date=end_date,
        status=MembershipStatus.ACTIVE,
        activated_by_id=actor.id,
        activated_at=now,
    )
    db.add(membership)
    db.flush()

    payment.membership_id = membership.id

    if req.coupon_id:
        coupon = db.get(Coupon, req.coupon_id)
        if coupon is not None:
            coupon.used_count = int(coupon.used_count or 0) + 1
            db.add(
                CouponRedemption(
                    coupon_id=coupon.id,
                    user_id=req.customer_id,
                    registration_id=None,
                    discount_amount=money(req.discount_snapshot),
                )
            )

    db.add(
        MembershipHistory(
            membership_id=membership.id,
            previous_status=None,
            new_status=MembershipStatus.ACTIVE.value,
            action="ACTIVATED_AFTER_MANUAL_VERIFICATION",
            note=f"Approved by {actor.email} (ref: {final_ref})",
            performed_by_id=actor.id,
        )
    )

    prev = req.status.value
    req.status = MembershipRequestStatus.APPROVED
    req.payment_reference = final_ref
    req.reviewed_by_id = actor.id
    req.reviewed_at = now
    req.approved_by_id = actor.id
    req.approved_at = now
    if admin_notes is not None:
        req.admin_notes = admin_notes.strip() or None

    create_notification(
        db,
        user_id=req.customer_id,
        title="Payment Approved — Membership Activated!",
        message=(
            f"Your payment of ₹{money(req.final_amount)} (ref: {final_ref}) has been verified and approved. "
            f"Your {req.plan_name_snapshot} membership ({membership.membership_number}) is now ACTIVE until "
            f"{end_date.strftime('%d %b %Y')}."
        ),
        notification_type=NotificationType.MEMBERSHIP,
        metadata={
            "request_id": str(req.id),
            "membership_id": str(membership.id),
            "membership_number": membership.membership_number,
        },
        email_to=req.customer.email if req.customer else None,
    )
    record_audit_log(
        db,
        actor=actor,
        action="APPROVE_PAYMENT_AND_ACTIVATE_MEMBERSHIP",
        entity_type="MembershipRequest",
        entity_id=req.id,
        previous_value={"status": prev},
        new_value={
            "status": MembershipRequestStatus.APPROVED.value,
            "payment_reference": final_ref,
            "amount": str(req.final_amount),
            "membership_number": membership.membership_number,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(req)
    db.refresh(membership)
    db.refresh(payment)
    event_broker.publish("membership_request_updated", {"request_id": str(req.id), "status": req.status.value})
    event_broker.publish("membership_updated", {"membership_id": str(membership.id), "status": "ACTIVE"})
    event_broker.publish("dashboard_updated", {"reason": "payment_approved"})
    return req, membership, payment


def reject_request_payment(
    db: Session,
    *,
    req: MembershipRequest,
    actor: User,
    reason: str,
    admin_notes: str | None = None,
    ip_address: str | None = None,
) -> MembershipRequest:
    req = _lock_request(db, req.id) or req
    if req.status in (MembershipRequestStatus.APPROVED, MembershipRequestStatus.CANCELLED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot reject a request in status {req.status.value}.",
        )
    prev = req.status.value
    now = utcnow()
    req.status = MembershipRequestStatus.REJECTED
    req.reviewed_by_id = actor.id
    req.reviewed_at = now
    req.rejection_reason = reason.strip()
    if admin_notes is not None:
        req.admin_notes = admin_notes.strip() or None

    # Mark any pending payment record as FAILED / REJECTED (never delete history!)
    pending_payments = db.scalars(
        select(Payment).where(
            Payment.membership_request_id == req.id,
            Payment.status == PaymentStatus.PENDING,
        )
    ).all()
    for p in pending_payments:
        p.status = PaymentStatus.FAILED
        p.confirmation_status = PaymentConfirmationStatus.REJECTED
        p.failure_reason = req.rejection_reason
        db.add(
            PaymentTransaction(
                payment_id=p.id,
                event_type="MANUAL_UPI_PAYMENT_REJECTED",
                status=PaymentStatus.FAILED.value,
                amount=p.amount,
                raw_payload={"reason": req.rejection_reason, "rejected_by": str(actor.id)},
            )
        )

    create_notification(
        db,
        user_id=req.customer_id,
        title="Payment Request Rejected",
        message=(
            f"Your payment request {req.request_number} could not be approved. "
            f"Reason: {req.rejection_reason}. Please contact MD Fitness or submit a new request."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"request_id": str(req.id), "reason": req.rejection_reason},
        email_to=req.customer.email if req.customer else None,
    )
    record_audit_log(
        db,
        actor=actor,
        action="REJECT_PAYMENT_REQUEST",
        entity_type="MembershipRequest",
        entity_id=req.id,
        previous_value={"status": prev},
        new_value={"status": "REJECTED", "reason": req.rejection_reason},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(req)
    event_broker.publish("membership_request_updated", {"request_id": str(req.id), "status": "REJECTED"})
    event_broker.publish("dashboard_updated", {"reason": "payment_rejected"})
    return req
