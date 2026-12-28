import csv
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.customers import serialize_membership, serialize_payment
from app.api.v1.plans import serialize_plan
from app.core.config import get_settings
from app.core.database import get_db
from app.core.events import event_broker
from app.core.rate_limit import client_ip
from app.core.security import hash_password, require_owner, require_staff_or_owner
from app.models.entities import (
    AdminProfile,
    AuditLog,
    Coupon,
    CustomerProfile,
    Membership,
    MembershipHistory,
    MembershipPlan,
    Payment,
    Registration,
    User,
)
from app.models.enums import (
    MembershipStatus,
    NotificationType,
    PaymentMethod,
    PaymentStatus,
    RegistrationStatus,
    UserRole,
)
from app.schemas.admin import (
    AuditLogResponse,
    GymSettingsPublic,
    GymSettingsUpdate,
    SendNotificationRequest,
    StaffCreateRequest,
    StaffResponse,
    StaffUpdateRequest,
)
from app.schemas.commerce import (
    ConfirmOfflinePaymentRequest,
    MembershipActionRequest,
    MembershipResponse,
    PaymentResponse,
    RefundRequest,
    RegistrationResponse,
)
from app.schemas.common import MessageResponse
from app.schemas.customer import AdminCustomerUpdate
from app.schemas.plan import (
    CouponCreate,
    CouponResponse,
    CouponUpdate,
    PlanCreate,
    PlanResponse,
    PlanStatusPatch,
    PlanUpdate,
)
from app.services.audit import record_audit_log
from app.services.membership_service import sync_expired_memberships
from app.services.notification_service import create_notification
from app.services.payment_service import confirm_offline_payment, initiate_refund
from app.services.pdf_service import generate_revenue_report_pdf
from app.services.pricing import ensure_utc, get_or_create_settings, money

router = APIRouter(prefix="/admin", tags=["Admin Portal"])
settings = get_settings()


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return base or "plan"


def _serialize_coupon(c: Coupon) -> CouponResponse:
    return CouponResponse(
        id=c.id,
        code=c.code,
        name=c.name,
        description=c.description,
        discount_type=c.discount_type,
        discount_value=money(c.discount_value),
        applicable_plan_ids=[str(x) for x in (c.applicable_plan_ids or [])],
        start_date=c.start_date,
        end_date=c.end_date,
        max_usage_limit=c.max_usage_limit,
        per_customer_limit=c.per_customer_limit,
        used_count=c.used_count,
        min_purchase_amount=money(c.min_purchase_amount),
        allow_stacking=c.allow_stacking,
        is_auto_apply=c.is_auto_apply,
        is_active=c.is_active,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _serialize_customer_row(u: User, db: Session) -> dict:
    p = u.customer_profile
    latest_m = db.scalar(
        select(Membership)
        .where(Membership.user_id == u.id)
        .order_by(Membership.end_date.desc())
    )
    total_paid = db.scalar(
        select(func.coalesce(func.sum(Payment.amount - Payment.refund_amount), 0)).where(
            Payment.user_id == u.id,
            Payment.status.in_(
                [PaymentStatus.SUCCESS, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED]
            ),
        )
    ) or Decimal("0.00")
    return {
        "id": str(u.id),
        "email": u.email,
        "phone": u.phone,
        "full_name": p.full_name if p else u.email,
        "date_of_birth": p.date_of_birth.isoformat() if (p and p.date_of_birth) else None,
        "gender": p.gender if p else None,
        "address": p.address if p else None,
        "emergency_contact_name": p.emergency_contact_name if p else None,
        "emergency_contact_phone": p.emergency_contact_phone if p else None,
        "fitness_goal": p.fitness_goal if p else None,
        "profile_completed": p.profile_completed if p else False,
        "is_active": u.is_active,
        "is_mobile_verified": u.is_mobile_verified,
        "current_membership_status": latest_m.status.value if latest_m else "NONE",
        "current_plan_name": latest_m.plan_name_snapshot if latest_m else None,
        "current_expiry": latest_m.end_date.isoformat() if latest_m else None,
        "total_paid": str(money(total_paid)),
        "created_at": u.created_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# 1. Dashboard & Analytics
# ---------------------------------------------------------------------------
@router.get("/dashboard")
def get_dashboard(
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    sync_expired_memberships(db)
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_customers = db.scalar(
        select(func.count(User.id)).where(User.role == UserRole.CUSTOMER)
    ) or 0
    new_customers_month = db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.CUSTOMER,
            User.created_at >= month_start,
        )
    ) or 0

    active_memberships = db.scalar(
        select(func.count(Membership.id)).where(Membership.status == MembershipStatus.ACTIVE)
    ) or 0
    expired_memberships = db.scalar(
        select(func.count(Membership.id)).where(Membership.status == MembershipStatus.EXPIRED)
    ) or 0
    suspended_memberships = db.scalar(
        select(func.count(Membership.id)).where(Membership.status == MembershipStatus.SUSPENDED)
    ) or 0
    cancelled_memberships = db.scalar(
        select(func.count(Membership.id)).where(Membership.status == MembershipStatus.CANCELLED)
    ) or 0

    pending_registrations = db.scalar(
        select(func.count(Registration.id)).where(
            Registration.status.in_([RegistrationStatus.DRAFT, RegistrationStatus.PENDING_PAYMENT])
        )
    ) or 0
    pending_payments = db.scalar(
        select(func.count(Payment.id)).where(Payment.status == PaymentStatus.PENDING)
    ) or 0

    successful_payments = db.scalars(
        select(Payment).where(
            Payment.status.in_(
                [PaymentStatus.SUCCESS, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED]
            )
        )
    ).all()

    total_revenue = Decimal("0.00")
    monthly_revenue = Decimal("0.00")
    method_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    method_counts: dict[str, int] = defaultdict(int)

    # Last 6 months buckets (YYYY-MM)
    months: list[str] = []
    cur_y, cur_m = now.year, now.month
    for i in range(5, -1, -1):
        m = cur_m - i
        y = cur_y
        while m <= 0:
            m += 12
            y -= 1
        months.append(f"{y:04d}-{m:02d}")

    rev_by_month: dict[str, Decimal] = {k: Decimal("0.00") for k in months}
    sales_by_month: dict[str, int] = {k: 0 for k in months}

    for p in successful_payments:
        net = max(Decimal("0.00"), money(p.amount) - money(p.refund_amount))
        total_revenue += net
        paid_dt = ensure_utc(p.paid_at or p.created_at)
        if paid_dt >= month_start:
            monthly_revenue += net
        key = paid_dt.strftime("%Y-%m")
        if key in rev_by_month:
            rev_by_month[key] += net
            sales_by_month[key] += 1
        label = p.payment_method.value.replace("_", " ").title()
        method_totals[label] += net
        method_counts[label] += 1

    # Popular plans
    all_memberships = db.scalars(select(Membership)).all()
    plan_counts: dict[str, int] = defaultdict(int)
    for m in all_memberships:
        plan_counts[m.plan_name_snapshot] += 1

    # New registration trends (last 6 months)
    all_customers = db.scalars(select(User).where(User.role == UserRole.CUSTOMER)).all()
    reg_by_month: dict[str, int] = {k: 0 for k in months}
    for u in all_customers:
        k = ensure_utc(u.created_at).strftime("%Y-%m")
        if k in reg_by_month:
            reg_by_month[k] += 1

    def _month_label(ym: str) -> str:
        y, mo = int(ym[:4]), int(ym[5:7])
        return date(y, mo, 1).strftime("%b %y")

    recent_payments = db.scalars(
        select(Payment).order_by(Payment.created_at.desc()).limit(6)
    ).all()

    return {
        "summary": {
            "total_customers": total_customers,
            "active_memberships": active_memberships,
            "expired_memberships": expired_memberships,
            "pending_registrations": pending_registrations,
            "pending_payments": pending_payments,
            "total_revenue": float(money(total_revenue)),
            "monthly_revenue": float(money(monthly_revenue)),
            "new_customers_this_month": new_customers_month,
        },
        "charts": {
            "monthly_revenue": [
                {"month": _month_label(k), "revenue": float(money(rev_by_month[k]))}
                for k in months
            ],
            "membership_sales": [
                {"month": _month_label(k), "sales": sales_by_month[k]}
                for k in months
            ],
            "membership_status": [
                {"name": "Active", "value": active_memberships},
                {"name": "Expired", "value": expired_memberships},
                {"name": "Suspended", "value": suspended_memberships},
                {"name": "Cancelled", "value": cancelled_memberships},
            ],
            "popular_plans": [
                {"plan": k, "members": v}
                for k, v in sorted(plan_counts.items(), key=lambda x: x[1], reverse=True)
            ],
            "payment_methods": [
                {"method": k, "amount": float(money(v)), "count": method_counts[k]}
                for k, v in method_totals.items()
            ],
            "registration_trends": [
                {"month": _month_label(k), "registrations": reg_by_month[k]}
                for k in months
            ],
        },
        "recent_payments": [serialize_payment(p).model_dump(mode="json") for p in recent_payments],
    }


# ---------------------------------------------------------------------------
# 2. Customers
# ---------------------------------------------------------------------------
@router.get("/customers")
def list_customers(
    search: str | None = Query(default=None),
    membership_status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    sync_expired_memberships(db)
    stmt = (
        select(User)
        .join(CustomerProfile, CustomerProfile.user_id == User.id, isouter=True)
        .where(User.role == UserRole.CUSTOMER)
    )
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.email.ilike(like),
                User.phone.ilike(like),
                CustomerProfile.full_name.ilike(like),
            )
        )
    if date_from:
        stmt = stmt.where(User.created_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        stmt = stmt.where(User.created_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))

    users = db.scalars(stmt.order_by(User.created_at.desc())).all()
    rows = [_serialize_customer_row(u, db) for u in users]
    if membership_status and membership_status.upper() != "ALL":
        target = membership_status.upper()
        rows = [r for r in rows if r["current_membership_status"] == target]

    total = len(rows)
    start = (page - 1) * page_size
    items = rows[start : start + page_size]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/customers/{customer_id}")
def get_customer_detail(
    customer_id: UUID,
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    u = db.get(User, customer_id)
    if u is None or u.role != UserRole.CUSTOMER:
        raise HTTPException(status_code=404, detail="Customer not found.")
    memberships = db.scalars(
        select(Membership).where(Membership.user_id == u.id).order_by(Membership.created_at.desc())
    ).all()
    payments = db.scalars(
        select(Payment).where(Payment.user_id == u.id).order_by(Payment.created_at.desc())
    ).all()
    registrations = db.scalars(
        select(Registration).where(Registration.user_id == u.id).order_by(Registration.created_at.desc())
    ).all()
    return {
        "customer": _serialize_customer_row(u, db),
        "memberships": [serialize_membership(m, include_history=True).model_dump(mode="json") for m in memberships],
        "payments": [serialize_payment(p).model_dump(mode="json") for p in payments],
        "registrations": [RegistrationResponse.model_validate(r, from_attributes=True).model_dump(mode="json") for r in registrations],
    }


@router.put("/customers/{customer_id}")
def update_customer(
    customer_id: UUID,
    payload: AdminCustomerUpdate,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    u = db.get(User, customer_id)
    if u is None or u.role != UserRole.CUSTOMER:
        raise HTTPException(status_code=404, detail="Customer not found.")
    p = u.customer_profile
    if p is None:
        p = CustomerProfile(user_id=u.id, full_name=u.email)
        db.add(p)

    prev = _serialize_customer_row(u, db)
    data = payload.model_dump(exclude_unset=True)
    if "email" in data and data["email"]:
        new_email = data["email"].lower().strip()
        if new_email != u.email:
            if db.scalar(select(User).where(User.email == new_email, User.id != u.id)):
                raise HTTPException(status_code=409, detail="Email already in use.")
            u.email = new_email
    if "phone" in data and data["phone"]:
        new_phone = "".join(ch for ch in data["phone"] if ch.isdigit())
        if new_phone != u.phone:
            if db.scalar(select(User).where(User.phone == new_phone, User.id != u.id)):
                raise HTTPException(status_code=409, detail="Phone number already in use.")
            u.phone = new_phone
    if "is_active" in data and data["is_active"] is not None:
        u.is_active = data["is_active"]
    for field in ("full_name", "date_of_birth", "gender", "address", "emergency_contact_name", "emergency_contact_phone", "fitness_goal"):
        if field in data:
            setattr(p, field, data[field])

    db.flush()
    new_state = _serialize_customer_row(u, db)
    record_audit_log(
        db,
        actor=actor,
        action="UPDATE_CUSTOMER",
        entity_type="User",
        entity_id=u.id,
        previous_value=prev,
        new_value=new_state,
        ip_address=client_ip(request),
    )
    db.commit()
    return new_state


# ---------------------------------------------------------------------------
# 3. Membership Plans (Owner only for writes)
# ---------------------------------------------------------------------------
@router.get("/plans", response_model=list[PlanResponse])
def admin_list_plans(
    include_archived: bool = Query(default=True),
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    stmt = select(MembershipPlan)
    if not include_archived:
        stmt = stmt.where(MembershipPlan.is_archived.is_(False))
    plans = db.scalars(stmt.order_by(MembershipPlan.sort_order.asc(), MembershipPlan.created_at.desc())).all()
    return [serialize_plan(p) for p in plans]


@router.post("/plans", response_model=PlanResponse, status_code=status.HTTP_201_CREATED)
def admin_create_plan(
    payload: PlanCreate,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    slug = _slugify(payload.name)
    counter = 1
    base_slug = slug
    while db.scalar(select(MembershipPlan).where(MembershipPlan.slug == slug)):
        counter += 1
        slug = f"{base_slug}-{counter}"

    plan = MembershipPlan(
        name=payload.name.strip(),
        slug=slug,
        description=payload.description.strip(),
        duration_days=payload.duration_days,
        original_price=money(payload.original_price),
        offer_price=money(payload.offer_price) if payload.offer_price is not None else None,
        facilities=payload.facilities,
        is_featured=payload.is_featured,
        is_active=payload.is_active,
        sort_order=payload.sort_order,
    )
    db.add(plan)
    db.flush()
    record_audit_log(
        db,
        actor=actor,
        action="CREATE_PLAN",
        entity_type="MembershipPlan",
        entity_id=plan.id,
        new_value={
            "name": plan.name,
            "duration_days": plan.duration_days,
            "original_price": str(plan.original_price),
            "offer_price": str(plan.offer_price) if plan.offer_price is not None else None,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(plan)
    event_broker.publish("plans_updated", {"plan_id": str(plan.id), "action": "created"})
    return serialize_plan(plan)


@router.put("/plans/{plan_id}", response_model=PlanResponse)
def admin_update_plan(
    plan_id: UUID,
    payload: PlanUpdate,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    plan = db.get(MembershipPlan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Membership plan not found.")

    prev = {
        "name": plan.name,
        "duration_days": plan.duration_days,
        "original_price": str(plan.original_price),
        "offer_price": str(plan.offer_price) if plan.offer_price is not None else None,
        "is_active": plan.is_active,
        "is_archived": plan.is_archived,
    }

    data = payload.model_dump(exclude_unset=True)
    clear_offer = data.pop("clear_offer_price", False)
    if clear_offer:
        plan.offer_price = None
    for k, v in data.items():
        if k in ("original_price", "offer_price") and v is not None:
            setattr(plan, k, money(v))
        elif k == "name" and isinstance(v, str):
            setattr(plan, k, v.strip())
        elif v is not None or k == "offer_price":
            setattr(plan, k, v)

    if plan.offer_price is not None and money(plan.offer_price) > money(plan.original_price):
        raise HTTPException(status_code=400, detail="Offer price cannot exceed original price.")

    record_audit_log(
        db,
        actor=actor,
        action="UPDATE_PLAN",
        entity_type="MembershipPlan",
        entity_id=plan.id,
        previous_value=prev,
        new_value={
            "name": plan.name,
            "duration_days": plan.duration_days,
            "original_price": str(plan.original_price),
            "offer_price": str(plan.offer_price) if plan.offer_price is not None else None,
            "is_active": plan.is_active,
            "is_archived": plan.is_archived,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(plan)
    event_broker.publish("plans_updated", {"plan_id": str(plan.id), "action": "updated"})
    return serialize_plan(plan)


@router.patch("/plans/{plan_id}/status", response_model=PlanResponse)
def admin_patch_plan_status(
    plan_id: UUID,
    payload: PlanStatusPatch,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    plan = db.get(MembershipPlan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Membership plan not found.")
    prev = {"is_active": plan.is_active, "is_archived": plan.is_archived}
    if payload.is_active is not None:
        plan.is_active = payload.is_active
    if payload.is_archived is not None:
        plan.is_archived = payload.is_archived
        if payload.is_archived:
            plan.is_active = False

    record_audit_log(
        db,
        actor=actor,
        action="PATCH_PLAN_STATUS",
        entity_type="MembershipPlan",
        entity_id=plan.id,
        previous_value=prev,
        new_value={"is_active": plan.is_active, "is_archived": plan.is_archived},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(plan)
    event_broker.publish("plans_updated", {"plan_id": str(plan.id), "action": "status"})
    return serialize_plan(plan)


# ---------------------------------------------------------------------------
# 4. Coupons & Discounts
# ---------------------------------------------------------------------------
@router.get("/coupons", response_model=list[CouponResponse])
def admin_list_coupons(
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    coupons = db.scalars(select(Coupon).order_by(Coupon.created_at.desc())).all()
    return [_serialize_coupon(c) for c in coupons]


@router.post("/coupons", response_model=CouponResponse, status_code=status.HTTP_201_CREATED)
def admin_create_coupon(
    payload: CouponCreate,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper() if payload.code else None
    if code and db.scalar(select(Coupon).where(Coupon.code == code)):
        raise HTTPException(status_code=409, detail="Coupon code already exists.")

    coupon = Coupon(
        code=code,
        name=payload.name.strip(),
        description=payload.description,
        discount_type=payload.discount_type,
        discount_value=money(payload.discount_value),
        applicable_plan_ids=[str(pid) for pid in payload.applicable_plan_ids],
        start_date=payload.start_date,
        end_date=payload.end_date,
        max_usage_limit=payload.max_usage_limit,
        per_customer_limit=payload.per_customer_limit,
        min_purchase_amount=money(payload.min_purchase_amount),
        allow_stacking=payload.allow_stacking,
        is_auto_apply=payload.is_auto_apply,
        is_active=payload.is_active,
    )
    db.add(coupon)
    db.flush()
    record_audit_log(
        db,
        actor=actor,
        action="CREATE_COUPON",
        entity_type="Coupon",
        entity_id=coupon.id,
        new_value={"code": coupon.code, "name": coupon.name, "value": str(coupon.discount_value)},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(coupon)
    event_broker.publish("plans_updated", {"coupon_id": str(coupon.id)})
    return _serialize_coupon(coupon)


@router.put("/coupons/{coupon_id}", response_model=CouponResponse)
def admin_update_coupon(
    coupon_id: UUID,
    payload: CouponUpdate,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    coupon = db.get(Coupon, coupon_id)
    if coupon is None:
        raise HTTPException(status_code=404, detail="Coupon not found.")

    prev = {"code": coupon.code, "is_active": coupon.is_active, "discount_value": str(coupon.discount_value)}
    data = payload.model_dump(exclude_unset=True)
    if "code" in data and data["code"] is not None:
        new_code = data["code"].strip().upper()
        if new_code and new_code != coupon.code:
            if db.scalar(select(Coupon).where(Coupon.code == new_code, Coupon.id != coupon.id)):
                raise HTTPException(status_code=409, detail="Coupon code already exists.")
        coupon.code = new_code or None
        del data["code"]
    if "applicable_plan_ids" in data and data["applicable_plan_ids"] is not None:
        coupon.applicable_plan_ids = [str(pid) for pid in data["applicable_plan_ids"]]
        del data["applicable_plan_ids"]
    for k, v in data.items():
        if k in ("discount_value", "min_purchase_amount") and v is not None:
            setattr(coupon, k, money(v))
        else:
            setattr(coupon, k, v)

    record_audit_log(
        db,
        actor=actor,
        action="UPDATE_COUPON",
        entity_type="Coupon",
        entity_id=coupon.id,
        previous_value=prev,
        new_value={"code": coupon.code, "is_active": coupon.is_active, "discount_value": str(coupon.discount_value)},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(coupon)
    event_broker.publish("plans_updated", {"coupon_id": str(coupon.id)})
    return _serialize_coupon(coupon)


# ---------------------------------------------------------------------------
# 5. Registrations & Payments & Refunds
# ---------------------------------------------------------------------------
@router.get("/registrations", response_model=list[RegistrationResponse])
def admin_list_registrations(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    stmt = select(Registration)
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(Registration.status == RegistrationStatus(status_filter.upper()))
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Registration.registration_number.ilike(like),
                Registration.full_name.ilike(like),
                Registration.phone.ilike(like),
                Registration.email.ilike(like),
            )
        )
    return db.scalars(stmt.order_by(Registration.created_at.desc()).limit(200)).all()


@router.get("/payments", response_model=list[PaymentResponse])
def admin_list_payments(
    status_filter: str | None = Query(default=None, alias="status"),
    method_filter: str | None = Query(default=None, alias="method"),
    search: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    stmt = select(Payment).join(Registration, Registration.id == Payment.registration_id)
    if status_filter and status_filter.upper() != "ALL":
        sf = status_filter.upper()
        if sf == "REFUNDS":
            stmt = stmt.where(
                Payment.status.in_([PaymentStatus.REFUNDED, PaymentStatus.PARTIALLY_REFUNDED])
            )
        else:
            stmt = stmt.where(Payment.status == PaymentStatus(sf))
    if method_filter and method_filter.upper() != "ALL":
        mf = method_filter.upper()
        if mf == "ONLINE":
            stmt = stmt.where(Payment.payment_method == PaymentMethod.RAZORPAY)
        elif mf == "OFFLINE":
            stmt = stmt.where(Payment.payment_method.in_([PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM]))
        else:
            stmt = stmt.where(Payment.payment_method == PaymentMethod(mf))
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Payment.receipt_number.ilike(like),
                Payment.gateway_payment_id.ilike(like),
                Payment.offline_reference.ilike(like),
                Registration.full_name.ilike(like),
                Registration.phone.ilike(like),
                Registration.registration_number.ilike(like),
            )
        )
    if date_from:
        stmt = stmt.where(Payment.created_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        stmt = stmt.where(Payment.created_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))

    payments = db.scalars(stmt.order_by(Payment.created_at.desc()).limit(300)).all()
    return [serialize_payment(p) for p in payments]


@router.post("/payments/{payment_id}/confirm-offline", response_model=PaymentResponse)
def admin_confirm_offline(
    payment_id: UUID,
    payload: ConfirmOfflinePaymentRequest,
    request: Request,
    actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    updated = confirm_offline_payment(
        db,
        payment=payment,
        actor=actor,
        offline_reference=payload.offline_reference,
        internal_notes=payload.internal_notes,
        ip_address=client_ip(request),
    )
    return serialize_payment(updated)


@router.post("/payments/{payment_id}/refund", response_model=PaymentResponse)
def admin_refund_payment(
    payment_id: UUID,
    payload: RefundRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    updated = initiate_refund(
        db,
        payment=payment,
        actor=actor,
        reason=payload.reason,
        amount=payload.amount,
        ip_address=client_ip(request),
    )
    return serialize_payment(updated)


# ---------------------------------------------------------------------------
# 6. Memberships
# ---------------------------------------------------------------------------
@router.get("/memberships", response_model=list[MembershipResponse])
def admin_list_memberships(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    sync_expired_memberships(db)
    stmt = select(Membership).join(User, User.id == Membership.user_id).join(
        CustomerProfile, CustomerProfile.user_id == User.id, isouter=True
    )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(Membership.status == MembershipStatus(status_filter.upper()))
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Membership.membership_number.ilike(like),
                Membership.plan_name_snapshot.ilike(like),
                User.email.ilike(like),
                User.phone.ilike(like),
                CustomerProfile.full_name.ilike(like),
            )
        )
    memberships = db.scalars(stmt.order_by(Membership.created_at.desc()).limit(300)).all()
    return [serialize_membership(m, include_history=True) for m in memberships]


def _change_membership_status(
    db: Session,
    *,
    membership_id: UUID,
    target_status: MembershipStatus,
    action: str,
    reason: str | None,
    actor: User,
    ip_address: str,
) -> MembershipResponse:
    m = db.get(Membership, membership_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Membership not found.")
    prev = m.status.value
    m.status = target_status
    if target_status == MembershipStatus.SUSPENDED:
        m.suspended_reason = reason
    elif target_status == MembershipStatus.CANCELLED:
        m.cancelled_reason = reason
    elif target_status == MembershipStatus.ACTIVE:
        m.suspended_reason = None

    db.add(
        MembershipHistory(
            membership_id=m.id,
            previous_status=prev,
            new_status=target_status.value,
            action=action,
            note=reason,
            performed_by_id=actor.id,
        )
    )
    record_audit_log(
        db,
        actor=actor,
        action=action,
        entity_type="Membership",
        entity_id=m.id,
        previous_value={"status": prev},
        new_value={"status": target_status.value, "reason": reason},
        ip_address=ip_address,
    )
    create_notification(
        db,
        user_id=m.user_id,
        title=f"Membership {target_status.value.title()}",
        message=f"Your membership {m.membership_number} status is now {target_status.value}."
        + (f" Reason: {reason}" if reason else ""),
        notification_type=NotificationType.MEMBERSHIP,
    )
    db.commit()
    db.refresh(m)
    event_broker.publish("membership_updated", {"membership_id": str(m.id), "status": target_status.value})
    return serialize_membership(m, include_history=True)


@router.post("/memberships/{membership_id}/suspend", response_model=MembershipResponse)
def suspend_membership(
    membership_id: UUID,
    payload: MembershipActionRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return _change_membership_status(
        db,
        membership_id=membership_id,
        target_status=MembershipStatus.SUSPENDED,
        action="SUSPEND_MEMBERSHIP",
        reason=payload.reason,
        actor=actor,
        ip_address=client_ip(request),
    )


@router.post("/memberships/{membership_id}/reactivate", response_model=MembershipResponse)
def reactivate_membership(
    membership_id: UUID,
    payload: MembershipActionRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    m = db.get(Membership, membership_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Membership not found.")
    if m.status != MembershipStatus.SUSPENDED:
        raise HTTPException(status_code=400, detail="Only suspended memberships can be reactivated.")
    if ensure_utc(m.end_date) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Cannot reactivate an expired membership.")
    return _change_membership_status(
        db,
        membership_id=membership_id,
        target_status=MembershipStatus.ACTIVE,
        action="REACTIVATE_MEMBERSHIP",
        reason=payload.reason,
        actor=actor,
        ip_address=client_ip(request),
    )


@router.post("/memberships/{membership_id}/cancel", response_model=MembershipResponse)
def cancel_membership(
    membership_id: UUID,
    payload: MembershipActionRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return _change_membership_status(
        db,
        membership_id=membership_id,
        target_status=MembershipStatus.CANCELLED,
        action="CANCEL_MEMBERSHIP",
        reason=payload.reason,
        actor=actor,
        ip_address=client_ip(request),
    )


# ---------------------------------------------------------------------------
# 7. Reports (JSON + CSV + PDF)
# ---------------------------------------------------------------------------
def _query_report_data(db: Session, date_from: date | None, date_to: date | None):
    now = datetime.now(timezone.utc)
    start_dt = (
        datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc)
        if date_from
        else now - timedelta(days=30)
    )
    end_dt = (
        datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc)
        if date_to
        else now
    )

    payments = db.scalars(
        select(Payment)
        .where(
            Payment.created_at >= start_dt,
            Payment.created_at <= end_dt,
            Payment.status.in_(
                [PaymentStatus.SUCCESS, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED]
            ),
        )
        .order_by(Payment.created_at.desc())
    ).all()

    pending_payments = db.scalar(
        select(func.count(Payment.id)).where(
            Payment.created_at >= start_dt,
            Payment.created_at <= end_dt,
            Payment.status == PaymentStatus.PENDING,
        )
    ) or 0
    new_customers = db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.CUSTOMER,
            User.created_at >= start_dt,
            User.created_at <= end_dt,
        )
    ) or 0
    expired_count = db.scalar(
        select(func.count(Membership.id)).where(
            Membership.status == MembershipStatus.EXPIRED,
            Membership.end_date >= start_dt,
            Membership.end_date <= end_dt,
        )
    ) or 0

    total_rev = Decimal("0.00")
    total_refunds = Decimal("0.00")
    by_day: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    by_method: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    by_plan: dict[str, dict] = defaultdict(lambda: {"count": 0, "revenue": Decimal("0.00")})

    for p in payments:
        net = max(Decimal("0.00"), money(p.amount) - money(p.refund_amount))
        total_rev += net
        total_refunds += money(p.refund_amount)
        day_k = ensure_utc(p.paid_at or p.created_at).strftime("%Y-%m-%d")
        by_day[day_k] += net
        by_method[p.payment_method.value] += net
        pname = p.registration.plan_name_snapshot if p.registration else "Unknown"
        by_plan[pname]["count"] += 1
        by_plan[pname]["revenue"] += net

    return {
        "start_dt": start_dt,
        "end_dt": end_dt,
        "payments": payments,
        "gross_revenue": money(total_rev + total_refunds),
        "total_refunds": money(total_refunds),
        "net_revenue": money(total_rev),
        "transactions_count": len(payments),
        "pending_payments_count": pending_payments,
        "new_customers_count": new_customers,
        "expired_memberships_count": expired_count,
        "by_day": [{"date": k, "revenue": float(money(v))} for k, v in sorted(by_day.items())],
        "by_method": [{"method": k.replace("_", " ").title(), "revenue": float(money(v))} for k, v in by_method.items()],
        "by_plan": [
            {"plan": k, "count": v["count"], "revenue": float(money(v["revenue"]))}
            for k, v in sorted(by_plan.items(), key=lambda x: x[1]["revenue"], reverse=True)
        ],
    }


@router.get("/reports/revenue")
def get_revenue_report(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    _actor: User = Depends(require_staff_or_owner),
    db: Session = Depends(get_db),
):
    data = _query_report_data(db, date_from, date_to)
    return {
        "date_from": data["start_dt"].date().isoformat(),
        "date_to": data["end_dt"].date().isoformat(),
        "gross_revenue": float(data["gross_revenue"]),
        "total_refunds": float(data["total_refunds"]),
        "net_revenue": float(data["net_revenue"]),
        "transactions_count": data["transactions_count"],
        "pending_payments_count": data["pending_payments_count"],
        "new_customers_count": data["new_customers_count"],
        "expired_memberships_count": data["expired_memberships_count"],
        "by_day": data["by_day"],
        "by_method": data["by_method"],
        "by_plan": data["by_plan"],
        "transactions": [serialize_payment(p).model_dump(mode="json") for p in data["payments"]],
    }


@router.get("/reports/export.csv")
def export_report_csv(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    _actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    data = _query_report_data(db, date_from, date_to)
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Receipt", "Registration", "Customer", "Phone", "Plan", "Method", "Status", "Amount (INR)", "Refunded (INR)"])
    for p in data["payments"]:
        r = p.registration
        writer.writerow([
            ensure_utc(p.paid_at or p.created_at).strftime("%Y-%m-%d %H:%M"),
            p.receipt_number,
            r.registration_number if r else "",
            r.full_name if r else "",
            r.phone if r else "",
            r.plan_name_snapshot if r else "",
            p.payment_method.value,
            p.status.value,
            str(money(p.amount)),
            str(money(p.refund_amount)),
        ])
    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="revenue-report.csv"'},
    )


@router.get("/reports/export.pdf")
def export_report_pdf(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    _actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    data = _query_report_data(db, date_from, date_to)
    gs = get_or_create_settings(db)
    pdf_bytes = generate_revenue_report_pdf(
        gym=gs,
        title="Revenue Report",
        date_range_label=f"Period: {data['start_dt'].strftime('%d %b %Y')} to {data['end_dt'].strftime('%d %b %Y')}",
        summary_rows=[
            ("Net Revenue", f"Rs. {data['net_revenue']:,.2f}"),
            ("Gross Revenue", f"Rs. {data['gross_revenue']:,.2f}"),
            ("Total Refunds", f"Rs. {data['total_refunds']:,.2f}"),
            ("Paid Transactions", str(data["transactions_count"])),
            ("Pending Payments", str(data["pending_payments_count"])),
            ("New Customers", str(data["new_customers_count"])),
        ],
        rows=[
            (
                ensure_utc(p.paid_at or p.created_at).strftime("%d %b %y"),
                p.receipt_number,
                p.registration.full_name if p.registration else "-",
                p.payment_method.value.replace("_", " "),
                f"{money(p.amount) - money(p.refund_amount):,.2f}",
            )
            for p in data["payments"]
        ],
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="revenue-report.pdf"'},
    )


# ---------------------------------------------------------------------------
# 8. Notifications Broadcast
# ---------------------------------------------------------------------------
@router.post("/notifications/send", response_model=MessageResponse)
def admin_send_notification(
    payload: SendNotificationRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    audience = payload.audience.upper()
    now = datetime.now(timezone.utc)

    if audience == "SPECIFIC_USERS" and payload.user_ids:
        recipients = db.scalars(select(User).where(User.id.in_(payload.user_ids))).all()
    elif audience == "ACTIVE_MEMBERS":
        ids = db.scalars(
            select(Membership.user_id).where(Membership.status == MembershipStatus.ACTIVE).distinct()
        ).all()
        recipients = db.scalars(select(User).where(User.id.in_(ids))).all() if ids else []
    elif audience == "EXPIRING_SOON":
        cutoff = now + timedelta(days=payload.expiring_within_days)
        ids = db.scalars(
            select(Membership.user_id).where(
                Membership.status == MembershipStatus.ACTIVE,
                Membership.end_date <= cutoff,
                Membership.end_date >= now,
            ).distinct()
        ).all()
        recipients = db.scalars(select(User).where(User.id.in_(ids))).all() if ids else []
    else:
        recipients = db.scalars(select(User).where(User.role == UserRole.CUSTOMER, User.is_active.is_(True))).all()

    for u in recipients:
        create_notification(
            db,
            user_id=u.id,
            title=payload.title.strip(),
            message=payload.message.strip(),
            notification_type=payload.notification_type,
            email_to=u.email if payload.notification_type in (NotificationType.EXPIRY_REMINDER, NotificationType.OFFER) else None,
        )

    record_audit_log(
        db,
        actor=actor,
        action="SEND_NOTIFICATION_BROADCAST",
        entity_type="Notification",
        new_value={"audience": audience, "count": len(recipients), "title": payload.title},
        ip_address=client_ip(request),
    )
    db.commit()
    return MessageResponse(message=f"Notification sent to {len(recipients)} recipient(s).")


# ---------------------------------------------------------------------------
# 9. Staff & Permissions (Owner only)
# ---------------------------------------------------------------------------
@router.get("/staff", response_model=list[StaffResponse])
def admin_list_staff(
    _actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    users = db.scalars(
        select(User)
        .where(User.role.in_([UserRole.OWNER, UserRole.STAFF]))
        .order_by(User.created_at.desc())
    ).all()
    return [
        StaffResponse(
            id=u.id,
            email=u.email,
            phone=u.phone,
            full_name=u.admin_profile.full_name if u.admin_profile else u.email,
            designation=u.admin_profile.designation if u.admin_profile else u.role.value,
            role=u.role,
            is_active=u.is_active,
            last_login_at=u.last_login_at,
            created_at=u.created_at,
        )
        for u in users
    ]


@router.post("/staff", response_model=StaffResponse, status_code=status.HTTP_201_CREATED)
def admin_create_staff(
    payload: StaffCreateRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    if payload.role == UserRole.CUSTOMER:
        raise HTTPException(status_code=400, detail="Staff role must be STAFF or OWNER.")
    email = payload.email.lower().strip()
    phone = "".join(ch for ch in payload.phone if ch.isdigit())
    if db.scalar(select(User).where(or_(User.email == email, User.phone == phone))):
        raise HTTPException(status_code=409, detail="Email or mobile number already exists.")

    u = User(
        email=email,
        phone=phone,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        is_mobile_verified=True,
        is_email_verified=True,
    )
    db.add(u)
    db.flush()
    profile = AdminProfile(
        user_id=u.id,
        full_name=payload.full_name.strip(),
        designation=payload.designation.strip(),
        permissions={"all": payload.role == UserRole.OWNER, "confirm_offline_payments": True},
    )
    db.add(profile)
    record_audit_log(
        db,
        actor=actor,
        action="CREATE_STAFF",
        entity_type="User",
        entity_id=u.id,
        new_value={"email": u.email, "role": u.role.value},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(u)
    return StaffResponse(
        id=u.id,
        email=u.email,
        phone=u.phone,
        full_name=profile.full_name,
        designation=profile.designation,
        role=u.role,
        is_active=u.is_active,
        last_login_at=u.last_login_at,
        created_at=u.created_at,
    )


@router.put("/staff/{staff_id}", response_model=StaffResponse)
def admin_update_staff(
    staff_id: UUID,
    payload: StaffUpdateRequest,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    u = db.get(User, staff_id)
    if u is None or u.role == UserRole.CUSTOMER:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    if u.id == actor.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")

    prev = {"role": u.role.value, "is_active": u.is_active}
    if payload.role is not None and payload.role != UserRole.CUSTOMER:
        u.role = payload.role
    if payload.is_active is not None:
        u.is_active = payload.is_active
    if u.admin_profile:
        if payload.full_name is not None:
            u.admin_profile.full_name = payload.full_name.strip()
        if payload.designation is not None:
            u.admin_profile.designation = payload.designation.strip()

    record_audit_log(
        db,
        actor=actor,
        action="UPDATE_STAFF",
        entity_type="User",
        entity_id=u.id,
        previous_value=prev,
        new_value={"role": u.role.value, "is_active": u.is_active},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(u)
    return StaffResponse(
        id=u.id,
        email=u.email,
        phone=u.phone,
        full_name=u.admin_profile.full_name if u.admin_profile else u.email,
        designation=u.admin_profile.designation if u.admin_profile else u.role.value,
        role=u.role,
        is_active=u.is_active,
        last_login_at=u.last_login_at,
        created_at=u.created_at,
    )


# ---------------------------------------------------------------------------
# 10. Settings & Audit Logs
# ---------------------------------------------------------------------------
@router.get("/settings", response_model=GymSettingsPublic)
def admin_get_settings(
    _actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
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
        online_payment_enabled=settings.razorpay_enabled,
        razorpay_key_id=settings.RAZORPAY_KEY_ID if settings.razorpay_enabled else None,
    )


@router.put("/settings", response_model=GymSettingsPublic)
def admin_update_settings(
    payload: GymSettingsUpdate,
    request: Request,
    actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    gs = get_or_create_settings(db)
    data = payload.model_dump(exclude_unset=True)
    prev = {"gym_name": gs.gym_name, "renewal_policy": gs.renewal_policy.value, "tax_rate": str(gs.tax_rate)}
    for k, v in data.items():
        if k == "tax_rate" and v is not None:
            setattr(gs, k, money(v))
        else:
            setattr(gs, k, v)

    record_audit_log(
        db,
        actor=actor,
        action="UPDATE_SETTINGS",
        entity_type="GymSettings",
        entity_id=gs.id,
        previous_value=prev,
        new_value={"gym_name": gs.gym_name, "renewal_policy": gs.renewal_policy.value, "tax_rate": str(gs.tax_rate)},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(gs)
    event_broker.publish("settings_updated", {"gym_name": gs.gym_name})
    return admin_get_settings(actor, db)


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def admin_list_audit_logs(
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _actor: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog)
    if action and action.strip():
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    return db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all()
