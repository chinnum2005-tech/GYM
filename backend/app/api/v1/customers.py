from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_customer
from app.models.entities import CustomerProfile, Membership, Payment, Registration, User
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
    conf_name = None
    if p.confirmed_by and p.confirmed_by.admin_profile:
        conf_name = p.confirmed_by.admin_profile.full_name
    elif p.confirmed_by:
        conf_name = p.confirmed_by.email
    return PaymentResponse(
        id=p.id,
        receipt_number=p.receipt_number,
        registration_id=p.registration_id,
        registration_number=reg.registration_number if reg else None,
        user_id=p.user_id,
        customer_name=reg.full_name if reg else None,
        customer_phone=reg.phone if reg else None,
        customer_email=reg.email if reg else None,
        membership_id=p.membership_id,
        plan_name=reg.plan_name_snapshot if reg else None,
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
