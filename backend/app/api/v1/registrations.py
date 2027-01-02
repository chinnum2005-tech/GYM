from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.events import event_broker
from app.core.rate_limit import rate_limiter
from app.core.security import get_current_user, require_any_permission, require_customer
from app.models.entities import Membership, Payment, Registration, User
from app.models.enums import (
    MembershipStatus,
    PaymentConfirmationStatus,
    PaymentStatus,
    RegistrationStatus,
    RegistrationType,
    UserRole,
)
from app.schemas.commerce import (
    RegistrationCreateRequest,
    RegistrationDetailsUpdate,
    RegistrationResponse,
)
from app.services.membership_service import generate_code
from app.services.pricing import calculate_price_breakdown

router = APIRouter(prefix="/registrations", tags=["Registrations"])


def _get_authorized_registration(db: Session, registration_id: UUID, user: User) -> Registration:
    reg = db.get(Registration, registration_id)
    if reg is None:
        raise HTTPException(status_code=404, detail="Registration not found.")
    if user.role == UserRole.CUSTOMER and reg.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied to this registration.")
    require_any_permission(db, user, "view_membership_requests", "view_customers")
    return reg


def _pending_payments(db: Session, registration_id: UUID) -> list[Payment]:
    return list(
        db.scalars(
            select(Payment).where(
                Payment.registration_id == registration_id, Payment.status == PaymentStatus.PENDING
            )
        )
    )


@router.post("", response_model=RegistrationResponse, status_code=status.HTTP_201_CREATED)
def create_registration(
    payload: RegistrationCreateRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"registration_create:{user.id}", max_requests=10, window_seconds=3600)
    # Authoritative backend pricing calculation
    bd = calculate_price_breakdown(
        db,
        plan_id=payload.plan_id,
        coupon_code=payload.coupon_code,
        user_id=user.id,
        strict_coupon=bool(payload.coupon_code and payload.coupon_code.strip()),
    )

    profile = user.customer_profile
    full_name = (payload.full_name or (profile.full_name if profile else "") or user.email).strip()
    email = (payload.email or user.email).lower().strip()
    phone = "".join(ch for ch in (payload.phone or user.phone) if ch.isdigit())

    # Auto-detect renewal if customer already has a membership
    has_prior = db.scalar(
        select(Membership.id).where(
            Membership.user_id == user.id,
            Membership.status.in_([MembershipStatus.ACTIVE, MembershipStatus.EXPIRED]),
        )
    )
    reg_type = RegistrationType.RENEWAL if (has_prior or payload.registration_type == RegistrationType.RENEWAL) else RegistrationType.NEW

    reg = Registration(
        registration_number=generate_code("REG"),
        user_id=user.id,
        plan_id=bd.plan.id,
        registration_type=reg_type,
        full_name=full_name,
        email=email,
        phone=phone,
        plan_name_snapshot=bd.plan.name,
        duration_days_snapshot=bd.plan.duration_days,
        original_price=bd.original_price,
        admission_fee_snapshot=bd.admission_fee,
        discount_amount=bd.total_discount,
        tax_rate=bd.tax_rate,
        tax_amount=bd.tax_amount,
        final_amount=bd.final_amount,
        coupon_id=bd.coupon.id if bd.coupon else None,
        coupon_code_snapshot=bd.coupon.code if bd.coupon else None,
        status=RegistrationStatus.DRAFT,
    )
    db.add(reg)
    db.commit()
    db.refresh(reg)
    event_broker.publish("registration_updated", {"registration_id": str(reg.id)})
    return reg


@router.get("/{registration_id}", response_model=RegistrationResponse)
def get_registration(
    registration_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_authorized_registration(db, registration_id, user)


@router.put("/{registration_id}/details", response_model=RegistrationResponse)
def update_registration_details(
    registration_id: UUID,
    payload: RegistrationDetailsUpdate,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    reg = _get_authorized_registration(db, registration_id, user)
    if reg.status not in (RegistrationStatus.DRAFT, RegistrationStatus.PENDING_PAYMENT):
        raise HTTPException(
            status_code=400,
            detail="Completed or cancelled registrations cannot be modified.",
        )

    if payload.full_name is not None:
        reg.full_name = payload.full_name.strip()
    if payload.email is not None:
        reg.email = payload.email.lower().strip()
    if payload.phone is not None:
        reg.phone = "".join(ch for ch in payload.phone if ch.isdigit())

    # Once payment has been requested the price is frozen; contact details stay editable.
    if _pending_payments(db, reg.id):
        new_code = (payload.coupon_code or "").strip().upper()
        if payload.clear_coupon or (payload.coupon_code is not None and new_code != (reg.coupon_code_snapshot or "")):
            raise HTTPException(status_code=409, detail="The price cannot change after payment was requested.")
        db.commit()
        db.refresh(reg)
        return reg

    # Always recalculate price from authoritative live plan + coupon rules
    coupon_to_use = None if payload.clear_coupon else (
        payload.coupon_code if payload.coupon_code is not None else reg.coupon_code_snapshot
    )
    bd = calculate_price_breakdown(
        db,
        plan_id=reg.plan_id,
        coupon_code=coupon_to_use,
        user_id=user.id,
        strict_coupon=bool(coupon_to_use and coupon_to_use.strip() and not payload.clear_coupon),
    )
    reg.plan_name_snapshot = bd.plan.name
    reg.duration_days_snapshot = bd.plan.duration_days
    reg.original_price = bd.original_price
    reg.admission_fee_snapshot = bd.admission_fee
    reg.discount_amount = bd.total_discount
    reg.tax_rate = bd.tax_rate
    reg.tax_amount = bd.tax_amount
    reg.final_amount = bd.final_amount
    reg.coupon_id = bd.coupon.id if bd.coupon else None
    reg.coupon_code_snapshot = bd.coupon.code if bd.coupon else None

    db.commit()
    db.refresh(reg)
    return reg


@router.post("/{registration_id}/cancel", response_model=RegistrationResponse)
def cancel_registration(
    registration_id: UUID,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    reg = _get_authorized_registration(db, registration_id, user)
    if reg.status == RegistrationStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Completed registrations cannot be cancelled.")
    reg.status = RegistrationStatus.CANCELLED
    for payment in _pending_payments(db, reg.id):
        payment.status = PaymentStatus.FAILED
        payment.confirmation_status = PaymentConfirmationStatus.REJECTED
        payment.failure_reason = "Registration cancelled by the member."
    db.commit()
    db.refresh(reg)
    event_broker.publish("registration_updated", {"registration_id": str(reg.id)})
    return reg
