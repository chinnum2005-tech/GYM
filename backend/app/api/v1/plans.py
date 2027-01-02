from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import client_ip, rate_limiter
from app.core.security import get_optional_user
from app.models.entities import MembershipPlan, User
from app.schemas.admin import GymSettingsPublic
from app.schemas.plan import PlanResponse, PricingQuoteRequest, PricingQuoteResponse
from app.services.pricing import calculate_price_breakdown, get_or_create_settings, money

router = APIRouter(tags=["Public & Plans"])
settings = get_settings()


def serialize_plan(plan: MembershipPlan) -> PlanResponse:
    orig = money(plan.original_price)
    offer = money(plan.offer_price) if plan.offer_price is not None else None
    effective = offer if (offer is not None and offer < orig) else orig
    admission = max(Decimal("0.00"), money(getattr(plan, "admission_fee", Decimal("0.00"))))
    disc_amt = max(Decimal("0.00"), money(orig - effective))
    disc_pct = int(round((disc_amt / orig) * 100)) if orig > 0 else 0
    return PlanResponse(
        id=plan.id,
        name=plan.name,
        slug=plan.slug,
        category=getattr(plan, "category", "GENERAL") or "GENERAL",
        description=plan.description,
        duration_days=plan.duration_days,
        original_price=orig,
        offer_price=offer,
        effective_price=effective,
        admission_fee=admission,
        total_with_admission=money(effective + admission),
        discount_amount=disc_amt,
        discount_percentage=disc_pct,
        facilities=plan.facilities or [],
        is_featured=plan.is_featured,
        is_active=plan.is_active,
        is_archived=plan.is_archived,
        sort_order=plan.sort_order,
        created_at=plan.created_at,
        updated_at=plan.updated_at,
    )


@router.get("/plans", response_model=list[PlanResponse])
def list_active_plans(db: Session = Depends(get_db)):
    plans = db.scalars(
        select(MembershipPlan)
        .where(MembershipPlan.is_active.is_(True), MembershipPlan.is_archived.is_(False))
        .order_by(MembershipPlan.sort_order.asc(), MembershipPlan.original_price.asc())
    ).all()
    return [serialize_plan(p) for p in plans]


@router.get("/plans/{plan_id}", response_model=PlanResponse)
def get_plan(plan_id: UUID, db: Session = Depends(get_db)):
    plan = db.get(MembershipPlan, plan_id)
    if plan is None or plan.is_archived or not plan.is_active:
        raise HTTPException(status_code=404, detail="Membership plan not found.")
    return serialize_plan(plan)


@router.post("/plans/quote", response_model=PricingQuoteResponse)
def get_pricing_quote(
    payload: PricingQuoteRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    if payload.coupon_code:
        rate_limiter.check(f"coupon_quote:{client_ip(request)}", max_requests=30, window_seconds=300)
    bd = calculate_price_breakdown(
        db,
        plan_id=payload.plan_id,
        coupon_code=payload.coupon_code,
        user_id=current_user.id if current_user else None,
        strict_coupon=False,
    )
    return PricingQuoteResponse(
        plan_id=bd.plan.id,
        plan_name=bd.plan.name,
        plan_category=getattr(bd.plan, "category", "GENERAL") or "GENERAL",
        duration_days=bd.plan.duration_days,
        original_price=bd.original_price,
        base_price=bd.base_price,
        admission_fee=bd.admission_fee,
        plan_discount=bd.plan_discount,
        coupon_discount=bd.coupon_discount,
        total_discount=bd.total_discount,
        subtotal_after_discount=bd.subtotal_after_discount,
        tax_name=bd.tax_name,
        tax_rate=bd.tax_rate,
        tax_amount=bd.tax_amount,
        final_amount=bd.final_amount,
        applied_coupon_code=bd.coupon.code if bd.coupon else None,
        applied_coupon_name=bd.coupon.name if bd.coupon else None,
        coupon_error=bd.coupon_error,
    )


@router.get("/settings/public", response_model=GymSettingsPublic)
def get_public_gym_settings(db: Session = Depends(get_db)):
    gs = get_or_create_settings(db)
    return GymSettingsPublic(
        gym_name=gs.gym_name,
        tagline=gs.tagline,
        about_text=gs.about_text,
        logo_url=gs.logo_url,
        address=gs.address,
        city=gs.city,
        phone=gs.phone,
        email=gs.email,
        website_url=gs.website_url,
        operating_hours=gs.operating_hours or {},
        google_maps_embed_url=gs.google_maps_embed_url,
        facilities=gs.facilities or [],
        upi_instructions=gs.upi_instructions,
        cash_instructions=gs.cash_instructions,
        renewal_policy=gs.renewal_policy,
        tax_enabled=gs.tax_enabled,
        tax_name=gs.tax_name,
        tax_rate=money(gs.tax_rate),
        allow_coupon_stacking=gs.allow_coupon_stacking,
        currency_symbol=gs.currency_symbol,
        upi_id=gs.upi_id,
        upi_payee_name=gs.upi_payee_name or gs.gym_name,
        upi_qr_configured=bool(gs.upi_qr_image_path),
        upi_qr_updated_at=gs.upi_qr_updated_at,
        sms_otp_enabled=get_settings().sms_otp_enabled,
    )
