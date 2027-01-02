from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import Coupon, CouponRedemption, GymSettings, MembershipPlan
from app.models.enums import DiscountType

TWO_PLACES = Decimal("0.01")


def money(value: Decimal | int | str | None) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_or_create_settings(db: Session) -> GymSettings:
    gs = db.scalar(select(GymSettings))
    if gs is None:
        gs = GymSettings(
            gym_name="MD Fitness",
            tagline="Train Hard. Live Strong.",
            about_text="A modern single-location performance gym equipped with competition strength hardware, precision cardio, and recovery zones.",
            address="123 Performance Boulevard, Indiranagar",
            city="Bengaluru",
            phone="+91 98765 43210",
            email="hello@mdfitness.gym",
            operating_hours={
                "Monday - Friday": "05:30 AM – 10:30 PM",
                "Saturday": "06:00 AM – 09:30 PM",
                "Sunday": "07:00 AM – 06:00 PM",
            },
            facilities=[
                "Strength & Free Weights Zone",
                "Olympic Lifting Platforms",
                "Cardio & Endurance Floor",
                "Functional Turf & Rig",
                "Recovery & Stretching Studio",
                "Locker Rooms & Rain Showers",
                "Personal Training",
                "InBody Composition Tracking",
            ],
        )
        db.add(gs)
        db.commit()
        db.refresh(gs)
    return gs


@dataclass
class PriceBreakdown:
    plan: MembershipPlan
    original_price: Decimal
    base_price: Decimal
    admission_fee: Decimal
    plan_discount: Decimal
    coupon: Coupon | None
    coupon_discount: Decimal
    total_discount: Decimal
    subtotal_after_discount: Decimal
    tax_name: str
    tax_rate: Decimal
    tax_amount: Decimal
    final_amount: Decimal
    coupon_error: str | None = None


def _compute_coupon_discount(coupon: Coupon, eligible_amount: Decimal) -> Decimal:
    if coupon.discount_type == DiscountType.PERCENTAGE:
        raw = eligible_amount * (money(coupon.discount_value) / Decimal("100"))
        return min(eligible_amount, money(raw))
    if coupon.discount_type == DiscountType.FIXED_AMOUNT:
        return min(eligible_amount, money(coupon.discount_value))
    if coupon.discount_type == DiscountType.SPECIAL_PRICE:
        special = money(coupon.discount_value)
        if special >= eligible_amount:
            return Decimal("0.00")
        return money(eligible_amount - special)
    return Decimal("0.00")


def validate_coupon_for_plan(
    db: Session,
    *,
    coupon_code: str,
    plan: MembershipPlan,
    user_id: UUID | None,
    eligible_amount: Decimal,
) -> tuple[Coupon | None, str | None]:
    code = coupon_code.strip().upper()
    if not code:
        return None, None

    coupon = db.scalar(select(Coupon).where(Coupon.code == code))
    if coupon is None:
        return None, "Coupon code not found."
    if not coupon.is_active:
        return None, "This coupon is no longer active."

    now = datetime.now(timezone.utc)
    if ensure_utc(coupon.start_date) > now:
        return None, "This coupon is not active yet."
    if ensure_utc(coupon.end_date) < now:
        return None, "This coupon has expired."

    if coupon.applicable_plan_ids:
        allowed = {str(pid) for pid in coupon.applicable_plan_ids}
        if str(plan.id) not in allowed:
            return None, "This coupon is not valid for the selected plan."

    if eligible_amount < money(coupon.min_purchase_amount):
        return (
            None,
            f"Minimum purchase of ₹{money(coupon.min_purchase_amount)} required for this coupon.",
        )

    if coupon.max_usage_limit is not None and coupon.used_count >= coupon.max_usage_limit:
        return None, "This coupon has reached its maximum usage limit."

    if user_id is not None:
        user_uses = db.scalar(
            select(func.count(CouponRedemption.id)).where(
                CouponRedemption.coupon_id == coupon.id,
                CouponRedemption.user_id == user_id,
            )
        ) or 0
        if user_uses >= coupon.per_customer_limit:
            return None, "You have already reached the usage limit for this coupon."

    return coupon, None


def calculate_price_breakdown(
    db: Session,
    *,
    plan_id: UUID,
    coupon_code: str | None = None,
    user_id: UUID | None = None,
    strict_coupon: bool = False,
) -> PriceBreakdown:
    plan = db.get(MembershipPlan, plan_id)
    if plan is None or plan.is_archived or not plan.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected membership plan is unavailable.",
        )

    settings = get_or_create_settings(db)
    original_price = money(plan.original_price)
    if plan.offer_price is not None and money(plan.offer_price) < original_price:
        base_price = money(plan.offer_price)
        plan_discount = money(original_price - base_price)
    else:
        base_price = original_price
        plan_discount = Decimal("0.00")

    applied_coupon: Coupon | None = None
    coupon_discount = Decimal("0.00")
    coupon_error: str | None = None

    if coupon_code and coupon_code.strip():
        # By default (allow_coupon_stacking=False), evaluate coupon against original price
        # and only apply if it gives a better discount (never stack).
        stacking_allowed = settings.allow_coupon_stacking
        candidate_base = base_price if stacking_allowed else original_price

        coupon, err = validate_coupon_for_plan(
            db,
            coupon_code=coupon_code,
            plan=plan,
            user_id=user_id,
            eligible_amount=candidate_base,
        )
        if err:
            coupon_error = err
            if strict_coupon:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)
        elif coupon is not None:
            can_stack = stacking_allowed and coupon.allow_stacking
            if can_stack:
                applied_coupon = coupon
                coupon_discount = _compute_coupon_discount(coupon, base_price)
            else:
                coupon_vs_orig = _compute_coupon_discount(coupon, original_price)
                if coupon_vs_orig >= plan_discount:
                    # Replace plan offer with better coupon discount (no stacking)
                    plan_discount = Decimal("0.00")
                    base_price = original_price
                    applied_coupon = coupon
                    coupon_discount = coupon_vs_orig
                else:
                    coupon_error = "A better plan offer is already applied (discounts cannot be combined)."
                    if strict_coupon:
                        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=coupon_error)
    else:
        # Check for active auto-apply discount if no coupon code provided
        now = datetime.now(timezone.utc)
        auto_coupons = db.scalars(
            select(Coupon).where(
                Coupon.is_active.is_(True),
                Coupon.is_auto_apply.is_(True),
                Coupon.start_date <= now,
                Coupon.end_date >= now,
            )
        ).all()
        best_discount = Decimal("0.00")
        best_coupon: Coupon | None = None
        for c in auto_coupons:
            if c.applicable_plan_ids and str(plan.id) not in {str(x) for x in c.applicable_plan_ids}:
                continue
            if original_price < money(c.min_purchase_amount):
                continue
            if c.max_usage_limit is not None and c.used_count >= c.max_usage_limit:
                continue
            d = _compute_coupon_discount(c, original_price)
            if d > best_discount:
                best_discount = d
                best_coupon = c
        if best_coupon is not None and best_discount > plan_discount:
            plan_discount = Decimal("0.00")
            base_price = original_price
            applied_coupon = best_coupon
            coupon_discount = best_discount

    total_discount = min(original_price, money(plan_discount + coupon_discount))
    admission_fee = max(Decimal("0.00"), money(getattr(plan, "admission_fee", Decimal("0.00"))))
    discounted_plan_total = max(Decimal("0.00"), money(original_price - total_discount))
    subtotal = money(discounted_plan_total + admission_fee)

    tax_rate = money(settings.tax_rate) if settings.tax_enabled else Decimal("0.00")
    tax_amount = money(subtotal * (tax_rate / Decimal("100"))) if settings.tax_enabled else Decimal("0.00")
    final_amount = money(subtotal + tax_amount)

    return PriceBreakdown(
        plan=plan,
        original_price=original_price,
        base_price=base_price,
        admission_fee=admission_fee,
        plan_discount=plan_discount,
        coupon=applied_coupon,
        coupon_discount=coupon_discount,
        total_discount=total_discount,
        subtotal_after_discount=subtotal,
        tax_name=settings.tax_name,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        final_amount=final_amount,
        coupon_error=coupon_error,
    )
