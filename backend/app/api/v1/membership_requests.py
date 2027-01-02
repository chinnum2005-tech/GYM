"""Customer & Admin routes for manual UPI QR-code payment requests."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.events import event_broker
from app.core.rate_limit import client_ip, rate_limiter
from app.core.security import (
    get_active_membership,
    get_current_user,
    get_user_permissions,
    require_customer,
    require_permission,
    utcnow,
)
from app.core.uploads import delete_stored_image, read_stored_image, save_validated_image
from app.models.entities import MembershipRequest, Payment, User
from app.models.enums import (
    MembershipRequestStatus,
    NotificationType,
    PaymentConfirmationStatus,
    PaymentMethod,
    PaymentStatus,
    UserRole,
)
from app.schemas.requests import (
    ApprovePaymentRequest,
    ConfirmRequestPaymentRequest,
    CustomerAccessStatusResponse,
    MarkUnderReviewRequest,
    MembershipRequestAssign,
    MembershipRequestCreate,
    MembershipRequestReject,
    MembershipRequestResponse,
    RecordOfflineRequestPayment,
    SendQrRequest,
)
from app.services.audit import record_audit_log
from app.services.membership_request_service import (
    _lock_request,
    _notify_admins,
    approve_request_payment_and_activate,
    mark_request_under_review,
    reject_request_payment,
    send_upi_qr_for_request,
    serialize_membership_request,
    submit_payment_proof,
)
from app.services.membership_service import generate_code, sync_expired_memberships
from app.services.notification_service import create_notification
from app.services.pricing import calculate_price_breakdown, money

router = APIRouter(tags=["Payment Requests & Manual UPI QR"])

_OPEN_STATUSES = (
    MembershipRequestStatus.REQUESTED,
    MembershipRequestStatus.QR_SENT,
    MembershipRequestStatus.PAYMENT_SUBMITTED,
    MembershipRequestStatus.UNDER_REVIEW,
)


def _private_image_response(data: bytes, mime: str, filename: str) -> Response:
    return Response(
        content=data,
        media_type=mime,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="{filename}"',
        },
    )


def _ensure_can_view_request(db: Session, user: User, mreq: MembershipRequest) -> None:
    if user.role == UserRole.OWNER:
        return
    if user.role == UserRole.CUSTOMER:
        if mreq.customer_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied.")
        return
    perms = get_user_permissions(db, user)
    if not any(p in perms for p in ("view_membership_requests", "view_payments", "confirm_payments", "send_payment_links")):
        raise HTTPException(status_code=403, detail="Permission denied.")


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
            latest_request=serialize_membership_request(latest_req, db, for_member=True) if latest_req else None,
            can_access_dashboard=True,
            can_submit_request=True,
        )

    stage = latest_req.status.value if latest_req else "REGISTERED"
    has_open_req = bool(latest_req and latest_req.status in _OPEN_STATUSES)
    return CustomerAccessStatusResponse(
        access_stage=stage,
        has_active_membership=False,
        membership_status="NONE",
        latest_request=serialize_membership_request(latest_req, db, for_member=True) if latest_req else None,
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
    rate_limiter.check(f"mreq_create:{user.id}", max_requests=10, window_seconds=3600)
    # Serialise submissions per member so two parallel requests cannot both pass the check.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    open_req = db.scalar(
        select(MembershipRequest).where(
            MembershipRequest.customer_id == user.id,
            MembershipRequest.status.in_(_OPEN_STATUSES),
        )
    )
    if open_req is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You already have an active payment request ({open_req.request_number}) with status {open_req.status.value}.",
        )

    bd = calculate_price_breakdown(
        db,
        plan_id=payload.plan_id,
        coupon_code=payload.coupon_code,
        user_id=user.id,
        strict_coupon=bool(payload.coupon_code and payload.coupon_code.strip()),
    )

    mreq = MembershipRequest(
        request_number=generate_code("MDF"),
        customer_id=user.id,
        plan_id=bd.plan.id,
        plan_name_snapshot=bd.plan.name,
        duration_days_snapshot=bd.plan.duration_days,
        plan_price_snapshot=bd.original_price,
        admission_fee_snapshot=bd.admission_fee,
        discount_snapshot=bd.total_discount,
        tax_rate_snapshot=bd.tax_rate,
        tax_amount_snapshot=bd.tax_amount,
        final_amount=bd.final_amount,
        coupon_id=bd.coupon.id if bd.coupon else None,
        coupon_code_snapshot=bd.coupon.code if bd.coupon else None,
        status=MembershipRequestStatus.REQUESTED,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(mreq)
    db.flush()

    cust_name = user.customer_profile.full_name if user.customer_profile else user.email
    _notify_admins(
        db,
        title="New Payment Request",
        message=f"{cust_name} submitted a payment request ({mreq.request_number}) for {bd.plan.name} — ₹{mreq.final_amount}.",
        metadata={"request_id": str(mreq.id), "request_number": mreq.request_number},
    )
    create_notification(
        db,
        user_id=user.id,
        title="Payment Request Submitted",
        message=(
            f"Your payment request {mreq.request_number} for {bd.plan.name} (₹{mreq.final_amount}) "
            f"has been received. MD Fitness will share the UPI QR code shortly."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"request_id": str(mreq.id), "request_number": mreq.request_number},
        email_to=user.email,
    )
    record_audit_log(
        db,
        actor=user,
        action="SUBMIT_PAYMENT_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        new_value={
            "request_number": mreq.request_number,
            "plan": mreq.plan_name_snapshot,
            "final_amount": str(mreq.final_amount),
            "status": mreq.status.value,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": mreq.status.value})
    return serialize_membership_request(mreq, db, for_member=True)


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
    return [serialize_membership_request(r, db, for_member=True) for r in rows]


@router.get("/membership-requests/{request_id}", response_model=MembershipRequestResponse)
def get_membership_request_detail(
    request_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    _ensure_can_view_request(db, user, mreq)
    return serialize_membership_request(mreq, db, for_member=user.role == UserRole.CUSTOMER)


@router.post("/membership-requests/{request_id}/submit-proof", response_model=MembershipRequestResponse)
async def member_submit_payment_proof(
    request_id: UUID,
    request: Request,
    payment_reference: str | None = Form(default=None, max_length=120),
    proof_notes: str | None = Form(default=None, max_length=1000),
    screenshot: UploadFile | None = File(default=None),
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None or mreq.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Payment request not found.")

    # Check everything cheap before writing to disk, so refused requests leave no files behind.
    rate_limiter.check(f"proof_upload:{user.id}", max_requests=10, window_seconds=600)
    if mreq.status not in (MembershipRequestStatus.QR_SENT, MembershipRequestStatus.PAYMENT_SUBMITTED):
        raise HTTPException(status_code=400, detail="Payment proof can only be submitted after the owner shares the UPI QR code.")

    shot_path: str | None = None
    shot_mime: str | None = None
    if screenshot is not None and screenshot.filename:
        shot_path, shot_mime = await save_validated_image(screenshot, "proofs")

    try:
        updated = submit_payment_proof(
            db,
            req=mreq,
            customer=user,
            payment_reference=payment_reference,
            screenshot_path=shot_path,
            screenshot_mime=shot_mime,
            proof_notes=proof_notes,
            ip_address=client_ip(request),
        )
    except Exception:
        delete_stored_image(shot_path)
        raise
    return serialize_membership_request(updated, db, for_member=True)


@router.get("/membership-requests/{request_id}/qr-image")
def get_request_qr_image(
    request_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    _ensure_can_view_request(db, user, mreq)
    if user.role == UserRole.CUSTOMER and mreq.status == MembershipRequestStatus.REQUESTED:
        raise HTTPException(status_code=403, detail="QR code has not been shared yet.")
    if not mreq.qr_snapshot_path:
        raise HTTPException(status_code=404, detail="No QR code attached to this request.")
    data, mime = read_stored_image(mreq.qr_snapshot_path)
    ext = "png" if mime == "image/png" else ("webp" if mime == "image/webp" else "jpg")
    return _private_image_response(data, mime, f"md-fitness-upi-qr.{ext}")


@router.get("/membership-requests/{request_id}/screenshot")
def get_request_screenshot(
    request_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    _ensure_can_view_request(db, user, mreq)
    if not mreq.screenshot_path:
        raise HTTPException(status_code=404, detail="No payment screenshot uploaded for this request.")
    data, mime = read_stored_image(mreq.screenshot_path)
    ext = "png" if mime == "image/png" else ("webp" if mime == "image/webp" else "jpg")
    return _private_image_response(data, mime, f"payment-proof-{mreq.request_number}.{ext}")


@router.post("/membership-requests/{request_id}/cancel", response_model=MembershipRequestResponse)
def cancel_my_membership_request(
    request_id: UUID,
    request: Request,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    mreq = _lock_request(db, request_id)
    if mreq is None or mreq.customer_id != user.id:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    if mreq.status not in (
        MembershipRequestStatus.REQUESTED,
        MembershipRequestStatus.QR_SENT,
    ):
        raise HTTPException(
            status_code=400,
            detail="Only REQUESTED or QR_SENT requests without submitted proof can be cancelled.",
        )
    prev = mreq.status.value
    mreq.status = MembershipRequestStatus.CANCELLED
    record_audit_log(
        db,
        actor=user,
        action="CANCEL_PAYMENT_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        previous_value={"status": prev},
        new_value={"status": "CANCELLED"},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    event_broker.publish("membership_request_updated", {"request_id": str(mreq.id), "status": "CANCELLED"})
    return serialize_membership_request(mreq, db, for_member=True)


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
            raise HTTPException(status_code=400, detail=f"Invalid payment request status '{status_filter}'.") from exc
        stmt = stmt.where(MembershipRequest.status == st)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                MembershipRequest.request_number.ilike(like),
                MembershipRequest.plan_name_snapshot.ilike(like),
                MembershipRequest.payment_reference.ilike(like),
                User.email.ilike(like),
                User.phone.ilike(like),
            )
        )
    rows = db.scalars(stmt.order_by(MembershipRequest.created_at.desc()).limit(300)).all()
    return [serialize_membership_request(r, db) for r in rows]


@router.get("/admin/membership-requests/{request_id}", response_model=MembershipRequestResponse)
def admin_get_membership_request(
    request_id: UUID,
    _actor: User = Depends(require_permission("view_membership_requests")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    return serialize_membership_request(mreq, db)


@router.post("/admin/membership-requests/{request_id}/send-qr", response_model=MembershipRequestResponse)
def admin_send_upi_qr(
    request_id: UUID,
    payload: SendQrRequest,
    request: Request,
    actor: User = Depends(require_permission("send_payment_links")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    updated = send_upi_qr_for_request(
        db,
        req=mreq,
        actor=actor,
        admin_notes=payload.admin_notes,
        send_email=payload.send_email,
        ip_address=client_ip(request),
    )
    return serialize_membership_request(updated, db)


@router.post("/admin/membership-requests/{request_id}/under-review", response_model=MembershipRequestResponse)
def admin_mark_under_review(
    request_id: UUID,
    payload: MarkUnderReviewRequest,
    request: Request,
    actor: User = Depends(require_permission("confirm_payments")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    updated = mark_request_under_review(
        db,
        req=mreq,
        actor=actor,
        admin_notes=payload.admin_notes,
        ip_address=client_ip(request),
    )
    return serialize_membership_request(updated, db)


@router.post("/admin/membership-requests/{request_id}/approve", response_model=MembershipRequestResponse)
def admin_approve_payment_request(
    request_id: UUID,
    payload: ApprovePaymentRequest,
    request: Request,
    actor: User = Depends(require_permission("confirm_payments")),
    db: Session = Depends(get_db),
):
    mreq = db.get(MembershipRequest, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    updated, _membership, _payment = approve_request_payment_and_activate(
        db,
        req=mreq,
        actor=actor,
        payment_reference=payload.payment_reference,
        payment_method=payload.payment_method,
        admin_notes=payload.admin_notes,
        verified_in_bank=payload.verified_in_bank,
        ip_address=client_ip(request),
    )
    return serialize_membership_request(updated, db)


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
        raise HTTPException(status_code=404, detail="Payment request not found.")
    updated = reject_request_payment(
        db,
        req=mreq,
        actor=actor,
        reason=payload.reason,
        ip_address=client_ip(request),
    )
    return serialize_membership_request(updated, db)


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
        raise HTTPException(status_code=404, detail="Payment request not found.")
    if payload.staff_id is not None:
        staff = db.get(User, payload.staff_id)
        if staff is None or staff.role not in (UserRole.OWNER, UserRole.STAFF) or not staff.is_active:
            raise HTTPException(status_code=404, detail="Assigned staff member not found or inactive.")
    mreq.assigned_staff_id = payload.staff_id
    record_audit_log(
        db,
        actor=actor,
        action="ASSIGN_PAYMENT_REQUEST",
        entity_type="MembershipRequest",
        entity_id=mreq.id,
        new_value={"assigned_staff_id": str(payload.staff_id) if payload.staff_id else None},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(mreq)
    return serialize_membership_request(mreq, db)


@router.post("/admin/membership-requests/{request_id}/record-offline-payment", response_model=MembershipRequestResponse)
def admin_record_offline_for_request(
    request_id: UUID,
    payload: RecordOfflineRequestPayment,
    request: Request,
    actor: User = Depends(require_permission("confirm_payments")),
    db: Session = Depends(get_db),
):
    if payload.payment_method not in (PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM, PaymentMethod.UPI_QR):
        raise HTTPException(status_code=400, detail="Use UPI_QR, CASH_AT_GYM, or UPI_AT_GYM.")
    mreq = _lock_request(db, request_id)
    if mreq is None:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    if mreq.status not in (
        MembershipRequestStatus.REQUESTED,
        MembershipRequestStatus.QR_SENT,
        MembershipRequestStatus.PAYMENT_SUBMITTED,
    ):
        raise HTTPException(status_code=400, detail="Cannot record offline payment in current status.")

    # One pending payment per request: supersede the member's own proof record, keep history.
    payment = db.scalar(
        select(Payment).where(
            Payment.membership_request_id == mreq.id, Payment.status == PaymentStatus.PENDING
        )
    )
    if payment is None:
        payment = Payment(receipt_number=generate_code("RCP"))
        db.add(payment)
    for field, value in dict(
        membership_request_id=mreq.id,
        user_id=mreq.customer_id,
        amount=money(mreq.final_amount),
        currency="INR",
        payment_method=payload.payment_method,
        status=PaymentStatus.PENDING,
        offline_reference=payload.offline_reference.strip(),
        internal_notes=payload.internal_notes,
        confirmation_status=PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION,
    ).items():
        setattr(payment, field, value)
    mreq.payment_reference = payment.offline_reference
    mreq.proof_submitted_at = utcnow()
    mreq.status = MembershipRequestStatus.PAYMENT_SUBMITTED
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
    return serialize_membership_request(mreq, db)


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
        raise HTTPException(status_code=404, detail="Payment request not found.")
    updated, _membership, _payment = approve_request_payment_and_activate(
        db,
        req=mreq,
        actor=actor,
        payment_reference=payload.offline_reference,
        payment_method=payload.payment_method or PaymentMethod.UPI_QR,
        admin_notes=payload.internal_notes,
        verified_in_bank=payload.verified_in_bank,
        ip_address=client_ip(request),
    )
    return serialize_membership_request(updated, db)
