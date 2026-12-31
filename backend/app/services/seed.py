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
    is_prod = settings.ENVIRONMENT.lower() == "production"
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
        if staff is None:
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
        else:
            print(f"[seed] STAFF account already exists: {staff.email}")

        # 4. Initial Membership Plans (matching PRD examples, editable from Admin Portal)
        starter_plans = [
            {
                "name": "Monthly",
                "slug": "monthly",
                "description": "Flexible 30-day all-access membership for consistent training.",
                "duration_days": 30,
                "original_price": Decimal("1500.00"),
                "offer_price": Decimal("1200.00"),
                "facilities": [
                    "Full gym floor access",
                    "Cardio & endurance zone",
                    "Locker rooms & showers",
                    "Free fitness assessment",
                ],
                "is_featured": False,
                "sort_order": 1,
            },
            {
                "name": "Quarterly",
                "slug": "quarterly",
                "description": "Build momentum over 90 days with guided progress tracking.",
                "duration_days": 90,
                "original_price": Decimal("4000.00"),
                "offer_price": Decimal("3500.00"),
                "facilities": [
                    "Full gym floor access",
                    "Cardio & Olympic lifting zone",
                    "2 InBody composition scans",
                    "Locker rooms & showers",
                ],
                "is_featured": True,
                "sort_order": 2,
            },
            {
                "name": "Half Yearly",
                "slug": "half-yearly",
                "description": "Six months of dedicated strength, conditioning, and recovery access.",
                "duration_days": 180,
                "original_price": Decimal("7000.00"),
                "offer_price": Decimal("6000.00"),
                "facilities": [
                    "All gym zones & recovery studio",
                    "4 InBody composition scans",
                    "1 Personal training intro session",
                    "Guest pass (1/month)",
                ],
                "is_featured": False,
                "sort_order": 3,
            },
            {
                "name": "Yearly",
                "slug": "yearly",
                "description": "Best annual value with full access to every facility and priority support.",
                "duration_days": 365,
                "original_price": Decimal("12000.00"),
                "offer_price": Decimal("10000.00"),
                "facilities": [
                    "Unlimited access to all zones",
                    "Monthly InBody composition scans",
                    "3 Personal training sessions",
                    "Guest passes (2/month)",
                    "Priority locker reservation",
                ],
                "is_featured": False,
                "sort_order": 4,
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
