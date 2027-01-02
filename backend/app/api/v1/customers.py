import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.events import event_broker
from app.core.rate_limit import client_ip
from app.core.security import (
    get_active_membership,
    hash_password,
    require_active_member,
    require_customer,
    utcnow,
    verify_password,
)
from app.core.uploads import delete_stored_image
from app.models.entities import (
    ContactChangeRequest,
    CustomerProfile,
    Membership,
    MembershipRequest,
    Notification,
    OtpCode,
    PasswordResetToken,
    Payment,
    RefreshToken,
    Registration,
    User,
)
from app.models.enums import (
    MembershipRequestStatus,
    MembershipStatus,
    PaymentStatus,
    UserRole,
)
from app.schemas.commerce import MembershipHistoryItem, MembershipResponse, PaymentResponse, RegistrationResponse
from app.schemas.common import MessageResponse
from app.schemas.customer import (
    CompleteProfileRequest,
    CustomerProfileResponse,
    CustomerProfileUpdate,
    DeleteAccountRequest,
)
from app.services.audit import record_audit_log
from app.services.membership_service import remaining_days_for, sync_expired_memberships

router = APIRouter(prefix="/customers", tags=["Customer Portal"])
settings = get_settings()


def _serialize_customer_profile(user: User, profile: CustomerProfile) -> CustomerProfileResponse:
    return CustomerProfileResponse(
        id=user.id,
        email=user.email,
        phone=user.phone,
        full_name=profile.full_name,
        date_of_birth=profile.date_of_birth,
        gender=profile.gender,
        address=profile.address,
        emergency_contact_name=profile.emergency_contact_name,
        emergency_contact_phone=profile.emergency_contact_phone,
        fitness_goal=profile.fitness_goal,
        profile_completed=profile.profile_completed,
        is_mobile_verified=user.is_mobile_verified,
        is_active=user.is_active,
        created_at=user.created_at,
        updated_at=profile.updated_at,
    )


def serialize_membership(m: Membership, include_history: bool = False) -> MembershipResponse:
    user = m.user
    cust_name = user.customer_profile.full_name if (user and user.customer_profile) else None
    hist = []
    if include_history:
        hist = [
            MembershipHistoryItem(
                id=h.id,
                previous_status=h.previous_status,
                new_status=h.new_status,
                action=h.action,
                note=h.note,
                created_at=h.created_at,
            )
            for h in m.history
        ]
    return MembershipResponse(
        id=m.id,
        membership_number=m.membership_number,
        qr_code_token=m.qr_code_token,
        verification_url=f"{settings.FRONTEND_BASE_URL.rstrip('/')}/verify/{m.qr_code_token}",
        user_id=m.user_id,
        customer_name=cust_name,
        customer_phone=user.phone if user else None,
        customer_email=user.email if user else None,
        plan_id=m.plan_id,
        registration_id=m.registration_id,
        source_request_id=m.source_request_id,
        plan_name_snapshot=m.plan_name_snapshot,
        duration_days_snapshot=m.duration_days_snapshot,
        price_paid=m.price_paid,
        original_price_snapshot=m.original_price_snapshot,
        discount_snapshot=m.discount_snapshot,
        start_date=m.start_date,
        end_date=m.end_date,
        remaining_days=remaining_days_for(m.end_date, m.status),
        status=m.status,
        suspended_reason=m.suspended_reason,
        cancelled_reason=m.cancelled_reason,
        created_at=m.created_at,
        history=hist,
    )


def serialize_payment(p: Payment, instructions: str | None = None) -> PaymentResponse:
    reg = p.registration
    mreq = p.membership_request
    conf_name = None
    if p.confirmed_by and p.confirmed_by.admin_profile:
        conf_name = p.confirmed_by.admin_profile.full_name
    elif p.confirmed_by:
        conf_name = p.confirmed_by.email
    cust_user = mreq.customer if mreq else None
    cust_name = (
        reg.full_name
        if reg
        else (
            cust_user.customer_profile.full_name
            if (cust_user and cust_user.customer_profile)
            else (cust_user.email if cust_user else None)
        )
    )
    return PaymentResponse(
        id=p.id,
        receipt_number=p.receipt_number,
        registration_id=p.registration_id,
        registration_number=reg.registration_number if reg else (mreq.request_number if mreq else None),
        user_id=p.user_id,
        customer_name=cust_name,
        customer_phone=reg.phone if reg else (cust_user.phone if cust_user else None),
        customer_email=reg.email if reg else (cust_user.email if cust_user else None),
        membership_id=p.membership_id,
        plan_name=reg.plan_name_snapshot if reg else (mreq.plan_name_snapshot if mreq else None),
        amount=p.amount,
        currency=p.currency,
        payment_method=p.payment_method,
        status=p.status,
        gateway_order_id=p.gateway_order_id,
        gateway_payment_id=p.gateway_payment_id,
        offline_reference=p.offline_reference,
        internal_notes=p.internal_notes,
        confirmed_by_name=conf_name,
        paid_at=p.paid_at,
        refund_amount=p.refund_amount,
        refund_status=p.refund_status,
        refund_reason=p.refund_reason,
        failure_reason=p.failure_reason,
        instructions=instructions,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.get("/me", response_model=CustomerProfileResponse)
def get_my_profile(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    profile = user.customer_profile
    if profile is None:
        raise HTTPException(status_code=404, detail="Customer profile not found.")
    return _serialize_customer_profile(user, profile)


@router.put("/me", response_model=CustomerProfileResponse)
def update_my_profile(
    payload: CustomerProfileUpdate,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    profile = user.customer_profile
    if profile is None:
        raise HTTPException(status_code=404, detail="Customer profile not found.")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(profile, k, v.strip() if isinstance(v, str) else v)

    # Automatically mark profile completed when all core fields are filled
    if all(
        [
            profile.full_name,
            profile.date_of_birth,
            profile.gender,
            profile.address,
            profile.emergency_contact_name,
            profile.emergency_contact_phone,
        ]
    ):
        profile.profile_completed = True

    db.commit()
    db.refresh(profile)
    return _serialize_customer_profile(user, profile)


@router.post("/me/complete-profile", response_model=CustomerProfileResponse)
def complete_my_profile(
    payload: CompleteProfileRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    profile = user.customer_profile
    if profile is None:
        raise HTTPException(status_code=404, detail="Customer profile not found.")
    profile.date_of_birth = payload.date_of_birth
    profile.gender = payload.gender.strip()
    profile.address = payload.address.strip()
    profile.emergency_contact_name = payload.emergency_contact_name.strip()
    profile.emergency_contact_phone = "".join(ch for ch in payload.emergency_contact_phone if ch.isdigit())
    if payload.fitness_goal is not None:
        profile.fitness_goal = payload.fitness_goal.strip()
    profile.profile_completed = True
    db.commit()
    db.refresh(profile)
    return _serialize_customer_profile(user, profile)


@router.get("/me/memberships", response_model=list[MembershipResponse])
def get_my_memberships(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    sync_expired_memberships(db)
    memberships = db.scalars(
        select(Membership)
        .where(Membership.user_id == user.id)
        .order_by(Membership.end_date.desc())
    ).all()
    return [serialize_membership(m, include_history=True) for m in memberships]


@router.get("/me/payments", response_model=list[PaymentResponse])
def get_my_payments(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    payments = db.scalars(
        select(Payment)
        .where(Payment.user_id == user.id)
        .order_by(Payment.created_at.desc())
    ).all()
    return [serialize_payment(p) for p in payments]


@router.get("/me/registrations", response_model=list[RegistrationResponse])
def get_my_registrations(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    regs = db.scalars(
        select(Registration)
        .where(Registration.user_id == user.id)
        .order_by(Registration.created_at.desc())
    ).all()
    return regs


@router.get("/me/dashboard")
def get_member_dashboard(
    user: User = Depends(require_active_member),
    db: Session = Depends(get_db),
):
    """Stage-B member-only endpoint: blocked (403) until membership is confirmed & active."""
    sync_expired_memberships(db)
    active = get_active_membership(db, user.id)
    if active is None:
        raise HTTPException(status_code=403, detail="Active membership required.")
    recent_payments = db.scalars(
        select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(5)
    ).all()
    notifs = db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(6)
    ).all()
    return {
        "membership": serialize_membership(active, include_history=True).model_dump(mode="json"),
        "recent_payments": [serialize_payment(p).model_dump(mode="json") for p in recent_payments],
        "notifications": [
            {
                "id": str(n.id),
                "title": n.title,
                "message": n.message,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in notifs
        ],
    }


@router.get("/me/benefits")
def get_member_benefits(
    user: User = Depends(require_active_member),
    db: Session = Depends(get_db),
):
    """Stage-B member-only endpoint returning active plan benefits."""
    active = get_active_membership(db, user.id)
    if active is None:
        raise HTTPException(status_code=403, detail="Active membership required.")
    return {
        "membership_number": active.membership_number,
        "plan_name": active.plan_name_snapshot,
        "facilities": active.plan.facilities if active.plan else [],
        "valid_until": active.end_date.isoformat(),
    }


_OPEN_REQUEST_STATUSES = (
    MembershipRequestStatus.REQUESTED,
    MembershipRequestStatus.QR_SENT,
    MembershipRequestStatus.PAYMENT_SUBMITTED,
    MembershipRequestStatus.UNDER_REVIEW,
)


@router.post("/me/delete-account", response_model=MessageResponse)
def delete_my_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    """Anonymize a member account while preserving payment and receipt records.

    Strictly limited to CUSTOMER accounts (never OWNER or STAFF). Blocked while
    a membership is active or any payment/request is open or under review.
    """
    if user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only member accounts can be deleted here. Owner and staff accounts cannot self-delete.",
        )
    if payload.confirmation.strip() != "DELETE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please type DELETE to confirm account deletion.",
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password. Account was not deleted.",
        )

    sync_expired_memberships(db)

    active_membership = get_active_membership(db, user.id)
    if active_membership is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot delete your account while membership {active_membership.membership_number} "
                f"is active (valid until {active_membership.end_date.strftime('%d %b %Y')}). "
                "Wait until it expires or ask the gym to cancel it first."
            ),
        )

    open_req = db.scalar(
        select(MembershipRequest).where(
            MembershipRequest.customer_id == user.id,
            MembershipRequest.status.in_(_OPEN_REQUEST_STATUSES),
        )
    )
    if open_req is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot delete your account while payment request {open_req.request_number} "
                f"is {open_req.status.value.replace('_', ' ').lower()}. "
                "Cancel the request or wait until verification finishes."
            ),
        )

    pending_payment = db.scalar(
        select(Payment).where(
            Payment.user_id == user.id,
            Payment.status == PaymentStatus.PENDING,
        )
    )
    if pending_payment is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot delete your account while payment {pending_payment.receipt_number} "
                "is pending review or confirmation."
            ),
        )

    now = utcnow()
    old_email = user.email
    old_phone = user.phone
    short_id = uuid4().hex[:12]
    anon_email = f"deleted-{short_id}@deleted.invalid"
    anon_phone = f"del-{short_id}"

    # Anonymize personal profile details
    profile = user.customer_profile
    if profile is not None:
        profile.full_name = "Deleted Member"
        profile.date_of_birth = None
        profile.gender = None
        profile.address = None
        profile.emergency_contact_name = None
        profile.emergency_contact_phone = None
        profile.fitness_goal = None
        profile.profile_completed = False

    # Anonymize contact snapshot on legacy registrations (keeps financial snapshots)
    regs = db.scalars(select(Registration).where(Registration.user_id == user.id)).all()
    for reg in regs:
        reg.full_name = "Deleted Member"
        reg.email = anon_email
        reg.phone = anon_phone
        reg.notes = None

    # Delete uploaded proof files ONLY on non-approved requests (keep approved payment records)
    deleted_files = 0
    mreqs = db.scalars(select(MembershipRequest).where(MembershipRequest.customer_id == user.id)).all()
    for mreq in mreqs:
        if mreq.status != MembershipRequestStatus.APPROVED:
            if mreq.screenshot_path and delete_stored_image(mreq.screenshot_path):
                deleted_files += 1
            mreq.screenshot_path = None
            mreq.screenshot_mime = None
            mreq.notes = None
            mreq.proof_notes = None

    # Invalidate memberships so cards and /verify/:code report invalid
    memberships = db.scalars(select(Membership).where(Membership.user_id == user.id)).all()
    for m in memberships:
        if m.status != MembershipStatus.CANCELLED:
            m.status = MembershipStatus.CANCELLED
            m.cancelled_reason = "Member account deleted"

    # Disable login & revoke all sessions/JWTs immediately
    user.email = anon_email
    user.phone = anon_phone
    user.password_hash = hash_password(secrets.token_urlsafe(48))
    user.is_active = False
    user.is_email_verified = False
    user.is_mobile_verified = False
    user.failed_login_attempts = 0
    user.locked_until = None
    user.totp_enabled = False
    user.totp_secret_encrypted = None
    user.totp_verified_at = None
    user.token_version = int(user.token_version or 0) + 1

    active_tokens = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    for rt in active_tokens:
        rt.revoked_at = now

    # Clean up personal ephemeral data (OTPs, reset tokens, contact changes, inbox notifications)
    db.execute(delete(OtpCode).where(or_(OtpCode.target == old_email, OtpCode.target == old_phone)))
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    db.execute(delete(ContactChangeRequest).where(ContactChangeRequest.user_id == user.id))
    db.execute(delete(Notification).where(Notification.user_id == user.id))

    record_audit_log(
        db,
        actor=None,
        action="MEMBER_ACCOUNT_DELETED",
        entity_type="User",
        entity_id=user.id,
        new_value={
            "anonymized": True,
            "deleted_proof_files": deleted_files,
            "revoked_sessions": len(active_tokens),
            "payments_retained": True,
        },
        ip_address=client_ip(request),
    )
    db.commit()

    response.delete_cookie("refresh_token", path="/")
    event_broker.publish("dashboard_updated", {"reason": "member_deleted"})
    return MessageResponse(
        message="Your account has been deleted and anonymized. Payment and receipt records remain retained for accounting compliance."
    )
