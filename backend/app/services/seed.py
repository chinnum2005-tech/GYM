"""Idempotent database seed script for initial gym setup.

Run with:
    python -m app.services.seed
"""

from decimal import Decimal
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.entities import AdminProfile, MembershipPlan, User
from app.models.enums import UserRole
from app.services.pricing import get_or_create_settings


def seed_database() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        # 1. Gym Settings singleton
        get_or_create_settings(db)

        # 2. Owner/Admin account
        owner = db.scalar(select(User).where(User.email == settings.SEED_OWNER_EMAIL.lower()))
        if owner is None:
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
                    designation="Owner / Admin",
                    permissions={"all": True},
                )
            )
            print(f"[seed] Created OWNER account: {owner.email}")
        else:
            print(f"[seed] OWNER account already exists: {owner.email}")

        # 3. Staff account
        staff = db.scalar(select(User).where(User.email == settings.SEED_STAFF_EMAIL.lower()))
        if staff is None:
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
