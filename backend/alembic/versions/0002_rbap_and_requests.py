"""Add granular RBAC, staff invitations, membership requests, and payment links.

Revision ID: 0002_rbap_and_requests
Revises: 581e0a44079c
Create Date: 2026-12-31 19:35:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0002_rbap_and_requests"
down_revision: Union[str, None] = "581e0a44079c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. roles
    op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_roles_name"), "roles", ["name"], unique=True)

    # 2. permissions
    op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("permission_key", sa.String(length=80), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_permissions_permission_key"), "permissions", ["permission_key"], unique=True)

    # 3. staff_permissions
    op.create_table(
        "staff_permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("staff_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["granted_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("staff_id", "permission_id", name="uq_staff_permission"),
    )
    op.create_index(op.f("ix_staff_permissions_permission_id"), "staff_permissions", ["permission_id"], unique=False)
    op.create_index(op.f("ix_staff_permissions_staff_id"), "staff_permissions", ["staff_id"], unique=False)

    # 4. staff_invitations
    op.create_table(
        "staff_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("designation", sa.String(length=100), nullable=False, server_default="Staff"),
        sa.Column("permission_keys", sa.JSON(), nullable=False),
        sa.Column("invitation_token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invited_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("PENDING", "ACCEPTED", "EXPIRED", "REVOKED", name="staff_invitation_status", native_enum=False),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["invited_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_staff_invitations_email"), "staff_invitations", ["email"], unique=False)
    op.create_index("ix_staff_invitations_email_status", "staff_invitations", ["email", "status"], unique=False)
    op.create_index(
        op.f("ix_staff_invitations_invitation_token_hash"),
        "staff_invitations",
        ["invitation_token_hash"],
        unique=True,
    )
    op.create_index(op.f("ix_staff_invitations_status"), "staff_invitations", ["status"], unique=False)

    # 5. membership_requests
    op.create_table(
        "membership_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_number", sa.String(length=40), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("plan_name_snapshot", sa.String(length=120), nullable=False),
        sa.Column("duration_days_snapshot", sa.Integer(), nullable=False),
        sa.Column("plan_price_snapshot", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("discount_snapshot", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0.00"),
        sa.Column("tax_rate_snapshot", sa.Numeric(precision=5, scale=2), nullable=False, server_default="0.00"),
        sa.Column("tax_amount_snapshot", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0.00"),
        sa.Column("final_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("coupon_id", sa.Uuid(), nullable=True),
        sa.Column("coupon_code_snapshot", sa.String(length=50), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING_ADMIN_REVIEW",
                "APPROVED",
                "PAYMENT_LINK_SENT",
                "PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION",
                "ACTIVATED",
                "REJECTED",
                "CANCELLED",
                name="membership_request_status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("assigned_staff_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("final_amount >= 0", name="ck_mreq_final_amount_nonneg"),
        sa.ForeignKeyConstraint(["assigned_staff_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["coupon_id"], ["coupons.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["customer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["plan_id"], ["membership_plans.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mreq_customer_status", "membership_requests", ["customer_id", "status"], unique=False)
    op.create_index(op.f("ix_membership_requests_customer_id"), "membership_requests", ["customer_id"], unique=False)
    op.create_index(op.f("ix_membership_requests_plan_id"), "membership_requests", ["plan_id"], unique=False)
    op.create_index(op.f("ix_membership_requests_request_number"), "membership_requests", ["request_number"], unique=True)
    op.create_index(op.f("ix_membership_requests_status"), "membership_requests", ["status"], unique=False)

    # 6. payment_links
    op.create_table(
        "payment_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("membership_request_id", sa.Uuid(), nullable=False),
        sa.Column("gateway_link_id", sa.String(length=120), nullable=True),
        sa.Column("payment_url", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
        sa.Column(
            "status",
            sa.Enum("CREATED", "SENT", "PAID", "EXPIRED", "CANCELLED", name="payment_link_status", native_enum=False),
            nullable=False,
        ),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount >= 0", name="ck_plink_amount_nonneg"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["membership_request_id"], ["membership_requests.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_payment_links_gateway_link_id"), "payment_links", ["gateway_link_id"], unique=True)
    op.create_index(op.f("ix_payment_links_membership_request_id"), "payment_links", ["membership_request_id"], unique=False)
    op.create_index(op.f("ix_payment_links_status"), "payment_links", ["status"], unique=False)
    op.create_index("ix_plink_request_status", "payment_links", ["membership_request_id", "status"], unique=False)

    # 7. Extend memberships (batch mode for SQLite + Postgres compatibility)
    with op.batch_alter_table("memberships") as batch_op:
        batch_op.alter_column("registration_id", existing_type=sa.Uuid(), nullable=True)
        batch_op.add_column(sa.Column("source_request_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("activated_by_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_unique_constraint("uq_memberships_source_request_id", ["source_request_id"])
        batch_op.create_foreign_key(
            "fk_memberships_source_request_id", "membership_requests", ["source_request_id"], ["id"], ondelete="RESTRICT"
        )
        batch_op.create_foreign_key(
            "fk_memberships_activated_by_id", "users", ["activated_by_id"], ["id"], ondelete="SET NULL"
        )

    # 8. Extend payments
    with op.batch_alter_table("payments") as batch_op:
        batch_op.alter_column("registration_id", existing_type=sa.Uuid(), nullable=True)
        batch_op.add_column(sa.Column("membership_request_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("payment_link_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                "confirmation_status",
                sa.Enum(
                    "NONE",
                    "AWAITING_ADMIN_CONFIRMATION",
                    "CONFIRMED",
                    "REJECTED",
                    name="payment_confirmation_status",
                    native_enum=False,
                ),
                nullable=False,
                server_default="NONE",
            )
        )
        batch_op.create_index("ix_payments_membership_request_id", ["membership_request_id"], unique=False)
        batch_op.create_index("ix_payments_payment_link_id", ["payment_link_id"], unique=False)
        batch_op.create_index("ix_payments_confirmation_status", ["confirmation_status"], unique=False)
        batch_op.create_foreign_key(
            "fk_payments_membership_request_id", "membership_requests", ["membership_request_id"], ["id"], ondelete="RESTRICT"
        )
        batch_op.create_foreign_key(
            "fk_payments_payment_link_id", "payment_links", ["payment_link_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("payments") as batch_op:
        batch_op.drop_constraint("fk_payments_payment_link_id", type_="foreignkey")
        batch_op.drop_constraint("fk_payments_membership_request_id", type_="foreignkey")
        batch_op.drop_index("ix_payments_confirmation_status")
        batch_op.drop_index("ix_payments_payment_link_id")
        batch_op.drop_index("ix_payments_membership_request_id")
        batch_op.drop_column("confirmation_status")
        batch_op.drop_column("confirmed_at")
        batch_op.drop_column("verified_at")
        batch_op.drop_column("payment_link_id")
        batch_op.drop_column("membership_request_id")
        batch_op.alter_column("registration_id", existing_type=sa.Uuid(), nullable=False)

    with op.batch_alter_table("memberships") as batch_op:
        batch_op.drop_constraint("fk_memberships_activated_by_id", type_="foreignkey")
        batch_op.drop_constraint("fk_memberships_source_request_id", type_="foreignkey")
        batch_op.drop_constraint("uq_memberships_source_request_id", type_="unique")
        batch_op.drop_column("activated_at")
        batch_op.drop_column("activated_by_id")
        batch_op.drop_column("source_request_id")
        batch_op.alter_column("registration_id", existing_type=sa.Uuid(), nullable=False)

    op.drop_table("payment_links")
    op.drop_table("membership_requests")
    op.drop_table("staff_invitations")
    op.drop_table("staff_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
