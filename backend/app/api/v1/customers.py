import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_active_membership, require_active_member, require_customer
from app.models.entities import CustomerProfile, Membership, Notification, Payment, Registration, User
from app.models.enums import MembershipStatus
from app.schemas.commerce import MembershipHistoryItem, MembershipResponse, PaymentResponse, RegistrationResponse
from app.schemas.customer import (
    CompleteProfileRequest,
    CustomerProfileResponse,
    CustomerProfileUpdate,
)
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


def serialize_membership(
    m: Membership, include_history: bool = False, *, for_member: bool = False
) -> MembershipResponse:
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
                # Members do not see which staff login approved them.
                note=re.sub(r"Approved by \S+@\S+", "Approved", h.note) if (for_member and h.note) else h.note,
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


def serialize_payment(
    p: Payment, instructions: str | None = None, *, for_member: bool = False
) -> PaymentResponse:
    reg = p.registration
    mreq = p.membership_request
    conf_name = None
    if p.confirmed_by and p.confirmed_by.admin_profile:
        conf_name = p.confirmed_by.admin_profile.full_name
    elif p.confirmed_by:
        conf_name = "MD Fitness" if for_member else p.confirmed_by.email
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
        internal_notes=None if for_member else p.internal_notes,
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
    return [serialize_membership(m, include_history=True, for_member=True) for m in memberships]


@router.get("/me/payments", response_model=list[PaymentResponse])
def get_my_payments(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    payments = db.scalars(
        select(Payment)
        .where(Payment.user_id == user.id)
        .order_by(Payment.created_at.desc())
    ).all()
    return [serialize_payment(p, for_member=True) for p in payments]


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
        "membership": serialize_membership(active, include_history=True, for_member=True).model_dump(mode="json"),
        "recent_payments": [serialize_payment(p, for_member=True).model_dump(mode="json") for p in recent_payments],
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
