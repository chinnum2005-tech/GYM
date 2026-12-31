"""Customer & Admin routes for Membership Requests and Payment Links."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.events import event_broker
from app.core.rate_limit import client_ip
from app.core.security import get_active_membership, require_customer, require_permission, utcnow
from app.models.entities import (
    MembershipRequest,
    Payment,
    PaymentLink,
    User,
)
from app.models.enums import (
    MembershipRequestStatus,
    NotificationType,
    PaymentConfirmationStatus,
    PaymentLinkStatus,
    PaymentMethod,
    PaymentStatus,
    UserRole,
)
from app.schemas.requests import (
    ConfirmRequestPaymentRequest,
    CustomerAccessStatusResponse,
    MembershipRequestAssign,
    MembershipRequestCreate,
    MembershipRequestReject,
    MembershipRequestResponse,
    PaymentLinkCreateRequest,
    PaymentLinkResponse,
    RecordOfflineRequestPayment,
)
from app.services.audit import record_audit_log
from app.services.membership_request_service import (
    _notify_admins,
    cancel_payment_link,
    confirm_request_payment_and_activate,
    generate_razorpay_payment_link,
    serialize_membership_request,
    serialize_payment_link,
)
from app.services.membership_service import generate_code, sync_expired_memberships
from app.services.notification_service import create_notification
from app.services.pricing import calculate_price_breakdown, money

router = APIRouter(tags=["Membership Requests & Payment Links"])


# ---------------------------------------------------------------------------
# Stage-A Customer Endpoints
# ---------------------------------------------------------------------------
@router.get("/customers/me/access-status", response_model=CustomerAccessStatusResponse)
def get_my_access_status(
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    sync_expired_memberships(db)
    active = get_active_membership(db, user.id)
    latest_req = db.scalar(
        select(MembershipRequest)
        .where(MembershipRequest.customer_id == user.id)
        .order_by(MembershipRequest.created_at.desc())
    )

    if active is not None:
        return CustomerAccessStatusResponse(
            access_stage="ACTIVE_MEMBER",
            has_active_membership=True,
            membership_status=active.status.value,
            active_membership_number=active.membership_number,
            active_plan_name=active.plan_name_snapshot,
            active_expiry=active.end_date,
            latest_request=serialize_membership_request(latest_req) if latest_req else None,
            can_access_dashboard=True,
            can_submit_request=True,
        )

    stage = latest_req.status.value if latest_req else "REGISTERED"
    # Allow submitting a fresh request only if no open in-progress request exists
    has_open_req = bool(
        latest_req
        and latest_req.status
        in (
            MembershipRequestStatus.PENDING_ADMIN_REVIEW,
            MembershipRequestStatus.APPROVED,
            MembershipRequestStatus.PAYMENT_LINK_SENT,
            MembershipRequestStatus.PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION,
        )
    )
    return CustomerAccessStatusResponse(
        access_stage=stage,
        has_active_membership=False,
        membership_status="NONE",
        latest_request=serialize_membership_request(latest_req) if latest_req else None,
        can_access_dashboard=False,
        can_submit_request=not has_open_req,
    )


@router.post("/membership-requests", response_model=MembershipRequestResponse, status_code=status.HTTP_201_CREATED)
def submit_membership_request(
    payload: MembershipRequestCreate,
    request: Request,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    # Prevent duplicate open requests from same customer
    open_req = db.scalar(
        select(MembershipRequest).where(
            MembershipRequest.customer_id == user.id,
            MembershipRequest.status.in_(
                [
                    MembershipRequestStatus.PENDING_ADMIN_REVIEW,
                    MembershipRequestStatus.APPROVED,
                    MembershipRequestStatus.PAYMENT_LINK_SENT,
                    MembershipRequestStatus.PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION,
                ]
            ),
        )
    )
    if open_req is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You already have an active request ({open_req.request_number}) with status {open_req.status.value}.",
        )

    # Authoritative backend pricing & coupon calculation
    bd = calculate_price_breakdown(
        db,
        plan_id=payload.plan_id,
        coupon_code=payload.coupon_code,
        user_id=user.id,
        strict_coupon=bool(payload.coupon_code and payload.coupon_code.strip()),
    )

    mreq = MembershipRequest(
        request_number=generate_code("AIG"),
        customer_id=user.id,
        plan_id=bd.plan.id,
        plan_name_snapshot=bd.plan.name,
        duration_days_snapshot=bd.plan.duration_days,
        plan_price_snapshot=bd.original_price,
        discount_snapshot=bd.total_discount,
        tax_rate_snapshot=bd.tax_rate,
        tax_amount_snapshot=bd.tax_amount,
        final_amount=bd.final_amount,
        coupon_id=bd.coupon.id if bd.coupon else None,
        coupon_code_snapshot=bd.coupon.code if bd.coupon else None,
        status=MembershipRequestStatus.PENDING_ADMIN_REVIEW,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(mreq)
    db.flush()

    cust_name = user.customer_profile.full_name if user.customer_profile else user.email
    _notify_admins(
        db,
        title="New Membership Request",
        message=f"{cust_name} requested {bd.plan.name} ({mreq.request_number}) for ₹{mreq.final_amount}.",
        metadata={"request_id": str(mreq.id), "request_number": mreq.request_number},
    )
    create_notification(
        db,
        user_id=user.id,
        title="Membership Request Submitted",
        message=(
            f"Your request {mreq.request_number} for {bd.plan.name} (₹{mreq.final_amount}) "
            f"is awaiting admin review. You will be notified once approved."
        ),
        notification_type=NotificationType.MEMBERSHIP,
        metadata={"request_id": str(mreq.id), "request_number": mreq.request_number},
        email_to=user.email,
    )
    record_audit_log(
        db,
        actor=user,
        action="SUBMIT_MEMBERSHIP_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        new_value={
            "request_number": mreq.request_number,
            "plan": mreq.plan_name_snapshot,
            "final_amount": str(mreq.final_amount),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": mreq.status.value})
    return serialize_membership_request(mreq)


@router.get("/membership-requests/me", response_model=list[MembershipRequestResponse])
def list_my_membership_requests(
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(MembershipRequest)
        .where(MembershipRequest.customer_id == user.id)
        .order_by(MembershipRequest.created_at.desc())
    ).all()
    return [serialize_membership_request(r) for r in rows]


@router.post("/membership-requests/{request_id}/cancel", response_model=MembershipRequestResponse)
def cancel_my_membership_request(
    request_id: UUID,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None or mreq.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    if mreq.status not in (
        MembershipRequestStatus.PENDING_ADMIN_REVIEW,
        MembershipRequestStatus.APPROVED,
    ):
        raise HTTPException(
            status_code=400,
            detail="Only pending or approved requests without payment can be cancelled.",
        )
    mreq.status = MembershipRequestStatus.CANCELLED
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": "CANCELLED"})
    return serialize_membership_request(mreq)


# ---------------------------------------------------------------------------
# Admin / Authorized Staff Endpoints (Granular Permission Enforcement)
# ---------------------------------------------------------------------------
@router.get("/admin/membership-requests", response_model=list[MembershipRequestResponse])
def admin_list_membership_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    _actor: User = Depends(require_permission("view_membership_requests")),
    db: Session = Depends(get_db),
):
    stmt = select(MembershipRequest).join(User, User.id == MembershipRequest.customer_id)
    if status_filter and status_filter.upper() != "ALL":
        try:
            st = MembershipRequestStatus(status_filter.upper())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid request status '{status_filter}'.") from exc
        stmt = stmt.where(MembershipRequest.status == st)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                MembershipRequest.request_number.ilike(like),
                MembershipRequest.plan_name_snapshot.ilike(like),
                User.email.ilike(like),
                User.phone.ilike(like),
            )
        )
    rows = db.scalars(stmt.order_by(MembershipRequest.created_at.desc()).limit(300)).all()
    return [serialize_membership_request(r) for r in rows]


@router.get("/admin/membership-requests/{request_id}", response_model=MembershipRequestResponse)
def admin_get_membership_request(
    request_id: UUID,
    _actor: User = Depends(require_permission("view_membership_requests")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    return serialize_membership_request(mreq)


@router.post("/admin/membership-requests/{request_id}/approve", response_model=MembershipRequestResponse)
def admin_approve_request(
    request_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("approve_membership_requests")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    if mreq.status != MembershipRequestStatus.PENDING_ADMIN_REVIEW:
        raise HTTPException(
            status_code=400,
            detail=f"Only PENDING_ADMIN_REVIEW requests can be approved (current: {mreq.status.value}).",
        )
    prev = mreq.status.value
    mreq.status = MembershipRequestStatus.APPROVED
    mreq.reviewed_by_id = actor.id
    mreq.reviewed_at = utcnow()
    mreq.rejection_reason = None

    create_notification(
        db,
        user_id=mreq.customer_id,
        title="Membership Request Approved",
        message=(
            f"Your request {mreq.request_number} for {mreq.plan_name_snapshot} (₹{mreq.final_amount}) "
            f"has been approved! Our team will send your payment link shortly."
        ),
        notification_type=NotificationType.MEMBERSHIP,
        metadata={"request_id": str(mreq.id)},
        email_to=mreq.customer.email if mreq.customer else None,
    )
    record_audit_log(
        db,
        actor=actor,
        action="APPROVE_MEMBERSHIP_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        previous_value={"status": prev},
        new_value={"status": mreq.status.value, "request_number": mreq.request_number},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": mreq.status.value})
    return serialize_membership_request(mreq)


@router.post("/admin/membership-requests/{request_id}/reject", response_model=MembershipRequestResponse)
def admin_reject_request(
    request_id: UUID,
    payload: MembershipRequestReject,
    request: Request,
    actor: User = Depends(require_permission("approve_membership_requests")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    if mreq.status in (MembershipRequestStatus.ACTIVATED, MembershipRequestStatus.CANCELLED):
        raise HTTPException(status_code=400, detail=f"Cannot reject an {mreq.status.value.lower()} request.")
    prev = mreq.status.value
    mreq.status = MembershipRequestStatus.REJECTED
    mreq.reviewed_by_id = actor.id
    mreq.reviewed_at = utcnow()
    mreq.rejection_reason = payload.reason.strip()

    create_notification(
        db,
        user_id=mreq.customer_id,
        title="Membership Request Update",
        message=f"Your request {mreq.request_number} was not approved. Reason: {mreq.rejection_reason}",
        notification_type=NotificationType.MEMBERSHIP,
        metadata={"request_id": str(mreq.id)},
        email_to=mreq.customer.email if mreq.customer else None,
    )
    record_audit_log(
        db,
        actor=actor,
        action="REJECT_MEMBERSHIP_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        previous_value={"status": prev},
        new_value={"status": "REJECTED", "reason": mreq.rejection_reason},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": "REJECTED"})
    return serialize_membership_request(mreq)


@router.post("/admin/membership-requests/{request_id}/assign", response_model=MembershipRequestResponse)
def admin_assign_request(
    request_id: UUID,
    payload: MembershipRequestAssign,
    request: Request,
    actor: User = Depends(require_permission("approve_membership_requests")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    if payload.staff_id is not None:
        staff = db.get(User, payload.staff_id)
        if staff is None or staff.role not in (UserRole.OWNER, UserRole.STAFF) or not staff.is_active:
            raise HTTPException(status_code=404, detail="Assigned staff member not found or inactive.")
    mreq.assigned_staff_id = payload.staff_id
    record_audit_log(
        db,
        actor=actor,
        action="ASSIGN_MEMBERSHIP_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        new_value={"assigned_staff_id": str(payload.staff_id) if payload.staff_id else None},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    return serialize_membership_request(mreq)


@router.post("/admin/membership-requests/{request_id}/payment-link", response_model=PaymentLinkResponse, status_code=status.HTTP_201_CREATED)
def admin_generate_payment_link(
    request_id: UUID,
    payload: PaymentLinkCreateRequest,
    request: Request,
    actor: User = Depends(require_permission("send_payment_links")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    pl = generate_razorpay_payment_link(
        db,
        req=mreq,
        actor=actor,
        expires_hours=payload.expires_hours,
        notes=payload.notes,
        send_email=payload.send_email,
        ip_address=client_ip(request),
    )
    return serialize_payment_link(pl)


@router.post("/admin/payment-links/{link_id}/resend", response_model=PaymentLinkResponse)
def admin_resend_payment_link(
    link_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("send_payment_links")),
    db: Session = Depends(get_db),
):
    pl = db.get(PaymentLink, link_id)
    if pl is None:
        raise HTTPException(status_code=404, detail="Payment link not found.")
    if pl.status not in (PaymentLinkStatus.CREATED, PaymentLinkStatus.SENT):
        raise HTTPException(status_code=400, detail=f"Cannot resend link in status {pl.status.value}.")

    mreq = pl.membership_request
    pl.status = PaymentLinkStatus.SENT
    pl.sent_at = utcnow()
    mreq.status = MembershipRequestStatus.PAYMENT_LINK_SENT
    create_notification(
        db,
        user_id=mreq.customer_id,
        title="Payment Link Reminder",
        message=f"Complete payment of ₹{pl.amount} for {mreq.request_number} here: {pl.payment_url}",
        notification_type=NotificationType.PAYMENT,
        metadata={"request_id": str(mreq.id), "payment_url": pl.payment_url},
        email_to=mreq.customer.email if mreq.customer else None,
    )
    record_audit_log(
        db,
        actor=actor,
        action="RESEND_PAYMENT_LINK",
        entity_type="PaymentLink",
        entity_id=pl.id,
        new_value={"request_number": mreq.request_number},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(pl)
    return serialize_payment_link(pl)


@router.post("/admin/payment-links/{link_id}/cancel", response_model=PaymentLinkResponse)
def admin_cancel_payment_link(
    link_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("send_payment_links")),
    db: Session = Depends(get_db),
):
    pl = db.get(PaymentLink, link_id)
    if pl is None:
        raise HTTPException(status_code=404, detail="Payment link not found.")
    updated = cancel_payment_link(db, pl=pl, actor=actor, ip_address=client_ip(request))
    return serialize_payment_link(updated)


@router.post("/admin/membership-requests/{request_id}/record-offline-payment", response_model=MembershipRequestResponse)
def admin_record_offline_for_request(
    request_id: UUID,
    payload: RecordOfflineRequestPayment,
    request: Request,
    actor: User = Depends(require_permission("confirm_payments")),
    db: Session = Depends(get_db),
):
    if payload.payment_method not in (PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM):
        raise HTTPException(status_code=400, detail="Use CASH_AT_GYM or UPI_AT_GYM for offline payments.")
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    if mreq.status not in (
        MembershipRequestStatus.APPROVED,
        MembershipRequestStatus.PAYMENT_LINK_SENT,
    ):
        raise HTTPException(status_code=400, detail="Request must be approved before recording offline payment.")

    payment = Payment(
        receipt_number=generate_code("RCP"),
        membership_request_id=mreq.id,
        user_id=mreq.customer_id,
        amount=money(mreq.final_amount),
        currency="INR",
        payment_method=payload.payment_method,
        status=PaymentStatus.PENDING,
        offline_reference=payload.offline_reference.strip(),
        internal_notes=payload.internal_notes,
        confirmation_status=PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION,
    )
    db.add(payment)
    mreq.status = MembershipRequestStatus.PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION
    record_audit_log(
        db,
        actor=actor,
        action="RECORD_OFFLINE_PAYMENT_FOR_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        new_value={
            "method": payload.payment_method.value,
            "offline_reference": payment.offline_reference,
            "amount": str(payment.amount),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": mreq.status.value})
    return serialize_membership_request(mreq)


@router.post("/admin/membership-requests/{request_id}/confirm-payment", response_model=MembershipRequestResponse)
def admin_confirm_request_payment(
    request_id: UUID,
    payload: ConfirmRequestPaymentRequest,
    request: Request,
    actor: User = Depends(require_permission("confirm_payments")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Membership request not found.")
    updated, _membership, _payment = confirm_request_payment_and_activate(
        db,
        req=mreq,
        actor=actor,
        payment_id=payload.payment_id,
        offline_reference=payload.offline_reference,
        payment_method=payload.payment_method,
        internal_notes=payload.internal_notes,
        ip_address=client_ip(request),
    )
    return serialize_membership_request(updated)
