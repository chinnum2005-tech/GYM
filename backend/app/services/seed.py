"""Idempotent database seed script for initial gym setup.

Run with:
    python -m app.services.seed
"""

from decimal import Decimal
from sqlalchemy import select

from app.core.config import INSECURE_DEFAULT_PASSWORDS, get_settings
from app.core.database import SessionLocal
from app.core.permissions import PERMISSION_DEFINITIONS, ROLE_DEFINITIONS
from app.core.security import hash_password
from app.models.entities import AdminProfile, MembershipPlan, Permission, Role, StaffPermission, User
from app.models.enums import UserRole
from app.services.pricing import get_or_create_settings


def _validate_seed_password(name: str, password: str, is_prod: bool) -> None:
    if not is_prod:
        return
    if not password or password in INSECURE_DEFAULT_PASSWORDS or len(password) < 10:
        raise RuntimeError(
            f"Refusing to seed {name} in production with a default or weak password. "
            f"Set a strong {name} environment variable (>= 10 characters)."
        )


def seed_database() -> None:
    settings = get_settings()
    is_prod = settings.is_production
    db = SessionLocal()
    try:
        # 1. Gym Settings singleton
        get_or_create_settings(db)

        # 1b. Canonical Roles & 18 Permissions
        for role_name, role_desc in ROLE_DEFINITIONS:
            if db.scalar(select(Role).where(Role.name == role_name)) is None:
                db.add(Role(name=role_name, description=role_desc))
        perm_by_key: dict[str, Permission] = {}
        for key, label, desc in PERMISSION_DEFINITIONS:
            existing_perm = db.scalar(select(Permission).where(Permission.permission_key == key))
            if existing_perm is None:
                existing_perm = Permission(permission_key=key, label=label, description=desc)
                db.add(existing_perm)
                db.flush()
            perm_by_key[key] = existing_perm

        # 2. Single dedicated Owner/Admin account (enforces ONLY ONE OWNER)
        any_owner = db.scalar(select(User).where(User.role == UserRole.OWNER))
        if any_owner is None:
            _validate_seed_password("SEED_OWNER_PASSWORD", settings.SEED_OWNER_PASSWORD, is_prod)
            owner = User(
                email=settings.SEED_OWNER_EMAIL.lower(),
                phone=settings.SEED_OWNER_PHONE,
                password_hash=hash_password(settings.SEED_OWNER_PASSWORD),
                role=UserRole.OWNER,
                is_active=True,
                is_mobile_verified=True,
                is_email_verified=True,
            )
            db.add(owner)
            db.flush()
            db.add(
                AdminProfile(
                    user_id=owner.id,
                    full_name="Gym Owner",
                    designation="Owner / Super Admin",
                    permissions={"all": True},
                )
            )
            print(f"[seed] Created dedicated OWNER account: {owner.email}")
            owner_record = owner
        else:
            print(f"[seed] Dedicated OWNER account already exists: {any_owner.email}")
            owner_record = any_owner

        # 3. Staff account
        staff = db.scalar(select(User).where(User.email == settings.SEED_STAFF_EMAIL.lower()))
        if staff is None and (not is_prod or settings.SEED_CREATE_STAFF):
            _validate_seed_password("SEED_STAFF_PASSWORD", settings.SEED_STAFF_PASSWORD, is_prod)
            staff = User(
                email=settings.SEED_STAFF_EMAIL.lower(),
                phone=settings.SEED_STAFF_PHONE,
                password_hash=hash_password(settings.SEED_STAFF_PASSWORD),
                role=UserRole.STAFF,
                is_active=True,
                is_mobile_verified=True,
                is_email_verified=True,
            )
            db.add(staff)
            db.flush()
            db.add(
                AdminProfile(
                    user_id=staff.id,
                    full_name="Front Desk Staff",
                    designation="Reception & Operations",
                    permissions={
                        "confirm_offline_payments": True,
                        "manage_customers": False,
                        "manage_plans": False,
                    },
                )
            )
            # Grant baseline operational permissions to the seeded front-desk staff account
            starter_staff_keys = [
                "view_dashboard",
                "view_customers",
                "view_membership_requests",
                "view_payments",
                "confirm_payments",
                "view_membership_plans",
            ]
            for pk in starter_staff_keys:
                perm_obj = perm_by_key.get(pk)
                if perm_obj is not None:
                    db.add(StaffPermission(staff_id=staff.id, permission_id=perm_obj.id, granted_by_id=owner_record.id))
            print(f"[seed] Created STAFF account: {staff.email}")
        elif staff is not None:
            print(f"[seed] STAFF account already exists: {staff.email}")

        # 4. Initial Approved MD Fitness Membership Plans (editable from Admin Portal)
        # Note: No Cardio pricing invented here — Cardio pricing/inclusion pending confirmation.
        starter_plans = [
            {
                "name": "Strength – 1 Month",
                "slug": "strength-1-month",
                "category": "STRENGTH",
                "description": "1-month Strength training access with full floor equipment and locker facilities.",
                "duration_days": 30,
                "original_price": Decimal("899.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Full strength & free weights floor",
                    "Pin-loaded & plate-loaded machines",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": False,
                "sort_order": 1,
            },
            {
                "name": "Strength – 3 Months",
                "slug": "strength-3-months",
                "category": "STRENGTH",
                "description": "3-month Strength plan designed to build real consistency and measurable progress.",
                "duration_days": 90,
                "original_price": Decimal("2499.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Full strength & free weights floor",
                    "Pin-loaded & plate-loaded machines",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": True,
                "sort_order": 2,
            },
            {
                "name": "Strength – 6 Months",
                "slug": "strength-6-months",
                "category": "STRENGTH",
                "description": "6-month Strength membership for committed lifters looking for strong value.",
                "duration_days": 180,
                "original_price": Decimal("4500.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Full strength & free weights floor",
                    "Pin-loaded & plate-loaded machines",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": False,
                "sort_order": 3,
            },
            {
                "name": "Strength – 12 Months",
                "slug": "strength-12-months",
                "category": "STRENGTH",
                "description": "Full-year Strength membership offering our lowest monthly effective rate.",
                "duration_days": 365,
                "original_price": Decimal("7999.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Full strength & free weights floor",
                    "Pin-loaded & plate-loaded machines",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": False,
                "sort_order": 4,
            },
            {
                "name": "CrossFit – 1 Month",
                "slug": "crossfit-1-month",
                "category": "CROSSFIT",
                "description": "1-month CrossFit access combining functional strength, conditioning, and turf workouts.",
                "duration_days": 30,
                "original_price": Decimal("1199.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Functional CrossFit rig & turf zone",
                    "Olympic lifting & conditioning gear",
                    "Full strength floor access",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": False,
                "sort_order": 5,
            },
            {
                "name": "CrossFit – 3 Months",
                "slug": "crossfit-3-months",
                "category": "CROSSFIT",
                "description": "3-month CrossFit training block to boost power, stamina, and mobility.",
                "duration_days": 90,
                "original_price": Decimal("2999.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Functional CrossFit rig & turf zone",
                    "Olympic lifting & conditioning gear",
                    "Full strength floor access",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": True,
                "sort_order": 6,
            },
            {
                "name": "CrossFit – 6 Months",
                "slug": "crossfit-6-months",
                "category": "CROSSFIT",
                "description": "6-month CrossFit membership for sustained conditioning and athletic performance.",
                "duration_days": 180,
                "original_price": Decimal("5299.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Functional CrossFit rig & turf zone",
                    "Olympic lifting & conditioning gear",
                    "Full strength floor access",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": False,
                "sort_order": 7,
            },
            {
                "name": "CrossFit – 12 Months",
                "slug": "crossfit-12-months",
                "category": "CROSSFIT",
                "description": "12-month CrossFit membership delivering the best annual value.",
                "duration_days": 365,
                "original_price": Decimal("8999.00"),
                "offer_price": None,
                "admission_fee": Decimal("500.00"),
                "facilities": [
                    "Functional CrossFit rig & turf zone",
                    "Olympic lifting & conditioning gear",
                    "Full strength floor access",
                    "Locker rooms & showers",
                    "One-time ₹500 admission fee",
                ],
                "is_featured": False,
                "sort_order": 8,
            },
            {
                "name": "PT Standard – 1 Month",
                "slug": "pt-standard-1-month",
                "category": "PT_STANDARD",
                "description": "1-month dedicated 1-on-1 Personal Training with structured form coaching and workouts.",
                "duration_days": 30,
                "original_price": Decimal("8000.00"),
                "offer_price": None,
                "admission_fee": Decimal("0.00"),
                "facilities": [
                    "Dedicated 1-on-1 certified trainer",
                    "Customized workout programming",
                    "Form correction & injury-safe progression",
                    "Weekly progress check-ins",
                ],
                "is_featured": False,
                "sort_order": 9,
            },
            {
                "name": "PT Standard – 3 Months",
                "slug": "pt-standard-3-months",
                "category": "PT_STANDARD",
                "description": "3-month Standard Personal Training program built for visible strength and body changes.",
                "duration_days": 90,
                "original_price": Decimal("20000.00"),
                "offer_price": None,
                "admission_fee": Decimal("0.00"),
                "facilities": [
                    "Dedicated 1-on-1 certified trainer",
                    "Customized workout programming",
                    "Form correction & injury-safe progression",
                    "Weekly progress & strength tracking",
                ],
                "is_featured": True,
                "sort_order": 10,
            },
            {
                "name": "Transformation Premium – 1 Month",
                "slug": "pt-transformation-1-month",
                "category": "PT_TRANSFORMATION",
                "description": "Intensive 1-month Transformation coaching combining training, nutrition guidance, and close accountability.",
                "duration_days": 30,
                "original_price": Decimal("12000.00"),
                "offer_price": None,
                "admission_fee": Decimal("0.00"),
                "facilities": [
                    "Priority 1-on-1 transformation coach",
                    "Personalized training & conditioning plan",
                    "Tailored nutrition & macro guidance",
                    "Detailed weekly body composition reviews",
                ],
                "is_featured": False,
                "sort_order": 11,
            },
            {
                "name": "Transformation Premium – 3 Months",
                "slug": "pt-transformation-3-months",
                "category": "PT_TRANSFORMATION",
                "description": "Complete 90-day flagship Transformation Premium coaching package for maximum results.",
                "duration_days": 90,
                "original_price": Decimal("32000.00"),
                "offer_price": None,
                "admission_fee": Decimal("0.00"),
                "facilities": [
                    "Priority 1-on-1 transformation coach",
                    "End-to-end 90-day transformation roadmap",
                    "Tailored nutrition & macro guidance",
                    "Daily accountability & progress reviews",
                ],
                "is_featured": True,
                "sort_order": 12,
            },
        ]

        created_plans = 0
        for p in starter_plans:
            exists = db.scalar(select(MembershipPlan).where(MembershipPlan.slug == p["slug"]))
            if exists is None:
                db.add(MembershipPlan(**p))
                created_plans += 1
        db.commit()
        print(f"[seed] Done. Plans created: {created_plans}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
