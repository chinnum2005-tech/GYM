"""Add plan categories, admission fees, and approved MD Fitness price list.

Revision ID: 0007_md_fitness_pricing
Revises: 0006_email_verification_backfill
Create Date: 2027-01-02 08:08:00
"""
from datetime import datetime, timezone
from decimal import Decimal
import json
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "0007_md_fitness_pricing"
down_revision: Union[str, None] = "0006_email_verification_backfill"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


LEGACY_SLUGS = ("monthly", "quarterly", "half-yearly", "yearly")

APPROVED_PLANS = [
    # Regular Gym Memberships — Strength (Admission Fee: ₹500)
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
    # Regular Gym Memberships — CrossFit (Admission Fee: ₹500)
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
    # Personal Training (PT) — Standard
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
    # Personal Training (PT) — Transformation Premium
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


def _has_column(insp: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in insp.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not _has_column(insp, "membership_plans", "category"):
        op.add_column(
            "membership_plans",
            sa.Column("category", sa.String(length=60), nullable=False, server_default="GENERAL"),
        )
        op.create_index("ix_membership_plans_category", "membership_plans", ["category"], unique=False, if_not_exists=True)

    if not _has_column(insp, "membership_plans", "admission_fee"):
        op.add_column(
            "membership_plans",
            sa.Column("admission_fee", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        )

    if not _has_column(insp, "registrations", "admission_fee_snapshot"):
        op.add_column(
            "registrations",
            sa.Column("admission_fee_snapshot", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        )

    if not _has_column(insp, "membership_requests", "admission_fee_snapshot"):
        op.add_column(
            "membership_requests",
            sa.Column("admission_fee_snapshot", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        )

    plans_tbl = sa.table(
        "membership_plans",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("slug", sa.String()),
        sa.column("category", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("duration_days", sa.Integer()),
        sa.column("original_price", sa.Numeric(12, 2)),
        sa.column("offer_price", sa.Numeric(12, 2)),
        sa.column("admission_fee", sa.Numeric(12, 2)),
        sa.column("facilities", sa.JSON()),
        sa.column("is_featured", sa.Boolean()),
        sa.column("is_active", sa.Boolean()),
        sa.column("is_archived", sa.Boolean()),
        sa.column("sort_order", sa.Integer()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )

    # Archive legacy placeholder plans safely (NEVER delete — preserves historical FKs & amounts)
    bind.execute(
        plans_tbl.update()
        .where(plans_tbl.c.slug.in_(LEGACY_SLUGS))
        .values(is_active=False, is_archived=True)
    )

    # Upsert the 12 approved MD Fitness plans idempotently by slug
    now = datetime.now(timezone.utc)
    for p in APPROVED_PLANS:
        existing_id = bind.execute(
            sa.select(plans_tbl.c.id).where(plans_tbl.c.slug == p["slug"])
        ).scalar_one_or_none()
        if existing_id is None:
            bind.execute(
                plans_tbl.insert().values(
                    id=uuid4(),
                    name=p["name"],
                    slug=p["slug"],
                    category=p["category"],
                    description=p["description"],
                    duration_days=p["duration_days"],
                    original_price=p["original_price"],
                    offer_price=p["offer_price"],
                    admission_fee=p["admission_fee"],
                    facilities=p["facilities"],
                    is_featured=p["is_featured"],
                    is_active=True,
                    is_archived=False,
                    sort_order=p["sort_order"],
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            bind.execute(
                plans_tbl.update()
                .where(plans_tbl.c.id == existing_id)
                .values(
                    name=p["name"],
                    category=p["category"],
                    description=p["description"],
                    duration_days=p["duration_days"],
                    original_price=p["original_price"],
                    offer_price=p["offer_price"],
                    admission_fee=p["admission_fee"],
                    facilities=p["facilities"],
                    is_featured=p["is_featured"],
                    is_active=True,
                    is_archived=False,
                    sort_order=p["sort_order"],
                    updated_at=now,
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    plans_tbl = sa.table(
        "membership_plans",
        sa.column("slug", sa.String()),
        sa.column("is_active", sa.Boolean()),
        sa.column("is_archived", sa.Boolean()),
    )
    approved_slugs = [p["slug"] for p in APPROVED_PLANS]
    bind.execute(
        plans_tbl.update()
        .where(plans_tbl.c.slug.in_(approved_slugs))
        .values(is_active=False, is_archived=True)
    )
    bind.execute(
        plans_tbl.update()
        .where(plans_tbl.c.slug.in_(LEGACY_SLUGS))
        .values(is_active=True, is_archived=False)
    )
