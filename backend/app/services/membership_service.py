import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.events import event_broker
from app.models.entities import (
    Coupon,
    CouponRedemption,
    Membership,
    MembershipHistory,
    Registration,
    User,
)
from app.models.enums import (
    MembershipStatus,
    NotificationType,
    RegistrationStatus,
    RenewalPolicy,
)
from app.services.notification_service import create_notification
from app.services.pricing import ensure_utc, get_or_create_settings


def generate_code(prefix: str) -> str:
    year = datetime.now(timezone.utc).year
    rand = secrets.token_hex(3).upper()
    return f"{prefix}-{year}-{rand}"


def generate_qr_token() -> str:
    # Opaque 32-char URL-safe token (contains zero PII)
    return secrets.token_urlsafe(24)


def sync_expired_memberships(db: Session) -> int:
    """Mark any active memberships whose end_date has passed as EXPIRED."""
    now = datetime.now(timezone.utc)
    overdue = db.scalars(
        select(Membership).where(
            Membership.status == MembershipStatus.ACTIVE,
            Membership.end_date < now,
        )
    ).all()
    count = 0
    for m in overdue:
        prev = m.status.value
        m.status = MembershipStatus.EXPIRED
        db.add(
            MembershipHistory(
                membership_id=m.id,
                previous_status=prev,
                new_status=MembershipStatus.EXPIRED.value,
                action="AUTO_EXPIRED",
                note="Membership reached its expiry date.",
            )
        )
        count += 1
    if count:
        db.commit()
    return count


def remaining_days_for(end_date: datetime, status: MembershipStatus) -> int:
    if status != MembershipStatus.ACTIVE:
        return 0
    now = datetime.now(timezone.utc)
    delta = ensure_utc(end_date) - now
    if delta.total_seconds() <= 0:
        return 0
    return max(1, int((delta.total_seconds() + 86399) // 86400))


def activate_membership_for_registration(
    db: Session,
    *,
    registration: Registration,
    actor: User | None = None,
    trigger_action: str = "PAYMENT_CONFIRMED",
    note: str | None = None,
) -> Membership:
    """Idempotently activate a membership once payment is verified or confirmed."""
    existing = db.scalar(
        select(Membership).where(Membership.registration_id == registration.id)
    )
    if existing is not None:
        return existing

    now = datetime.now(timezone.utc)
    settings = get_or_create_settings(db)

    start_date = now
    if settings.renewal_policy == RenewalPolicy.STACK_AFTER_EXPIRY:
        latest_active = db.scalar(
            select(Membership)
            .where(
                Membership.user_id == registration.user_id,
                Membership.status == MembershipStatus.ACTIVE,
                Membership.end_date > now,
            )
            .order_by(Membership.end_date.desc())
        )
        if latest_active is not None:
            start_date = ensure_utc(latest_active.end_date)

    end_date = start_date + timedelta(days=registration.duration_days_snapshot)

    membership = Membership(
        membership_number=generate_code("AIG"),
        qr_code_token=generate_qr_token(),
        user_id=registration.user_id,
        plan_id=registration.plan_id,
        registration_id=registration.id,
        plan_name_snapshot=registration.plan_name_snapshot,
        duration_days_snapshot=registration.duration_days_snapshot,
        price_paid=registration.final_amount,
        original_price_snapshot=registration.original_price,
        discount_snapshot=registration.discount_amount,
        start_date=start_date,
        end_date=end_date,
        status=MembershipStatus.ACTIVE,
    )
    try:
        with db.begin_nested():
            db.add(membership)
            db.flush()
    except IntegrityError:
        # Concurrent activation created the membership first — return it idempotently
        existing = db.scalar(
            select(Membership).where(Membership.registration_id == registration.id)
        )
        if existing is not None:
            return existing
        raise

    registration.status = RegistrationStatus.COMPLETED

    # Record coupon redemption idempotently if a coupon was applied
    if registration.coupon_id is not None:
        existing_redemption = db.scalar(
            select(CouponRedemption).where(
                CouponRedemption.registration_id == registration.id
            )
        )
        if existing_redemption is None:
            db.add(
                CouponRedemption(
                    coupon_id=registration.coupon_id,
                    user_id=registration.user_id,
                    registration_id=registration.id,
                    discount_amount=registration.discount_amount,
                )
            )
            coupon = db.get(Coupon, registration.coupon_id)
            if coupon is not None:
                coupon.used_count += 1

    db.add(
        MembershipHistory(
            membership_id=membership.id,
            previous_status=MembershipStatus.PENDING.value,
            new_status=MembershipStatus.ACTIVE.value,
            action=trigger_action,
            note=note or f"Activated via {registration.registration_number}.",
            performed_by_id=actor.id if actor else None,
        )
    )

    create_notification(
        db,
        user_id=registration.user_id,
        title="Membership Activated",
        message=(
            f"Welcome! Your {registration.plan_name_snapshot} membership "
            f"({membership.membership_number}) is active from "
            f"{start_date.strftime('%d %b %Y')} to {end_date.strftime('%d %b %Y')}."
        ),
        notification_type=NotificationType.MEMBERSHIP,
        metadata={
            "membership_id": str(membership.id),
            "membership_number": membership.membership_number,
        },
        email_to=registration.email,
    )

    event_broker.publish(
        "membership_updated",
        {"user_id": str(registration.user_id), "membership_id": str(membership.id)},
    )
    return membership
