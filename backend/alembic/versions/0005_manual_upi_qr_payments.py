"""Replace Razorpay workflow with manual UPI QR code payment fields & rename gym to MD Fitness.

Revision ID: 0005_manual_upi_qr_payments
Revises: 0004_single_owner_constraint
Create Date: 2026-12-31 20:15:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0005_manual_upi_qr_payments"
down_revision: Union[str, None] = "0004_single_owner_constraint"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("gym_settings") as batch_op:
        batch_op.add_column(sa.Column("upi_id", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("upi_payee_name", sa.String(length=150), nullable=True))
        batch_op.add_column(sa.Column("upi_qr_image_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("upi_qr_updated_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("membership_requests") as batch_op:
        batch_op.add_column(sa.Column("qr_sent_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("qr_sent_by_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("qr_snapshot_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("upi_id_snapshot", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("upi_payee_snapshot", sa.String(length=150), nullable=True))
        batch_op.add_column(sa.Column("payment_reference", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("screenshot_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("screenshot_mime", sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column("proof_submitted_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("proof_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("admin_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("approved_by_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_membership_requests_payment_reference", ["payment_reference"], unique=False)
        batch_op.create_foreign_key(
            "fk_mreq_qr_sent_by_id", "users", ["qr_sent_by_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_mreq_approved_by_id", "users", ["approved_by_id"], ["id"], ondelete="SET NULL"
        )

    # Non-destructively map legacy statuses to the 7 manual UPI QR payment statuses
    conn = op.get_bind()
    if not op.get_context().as_sql:
        conn.execute(
            sa.text(
                "UPDATE membership_requests SET status = 'REQUESTED' WHERE status = 'PENDING_ADMIN_REVIEW'"
            )
        )
        conn.execute(
            sa.text(
                "UPDATE membership_requests SET status = 'QR_SENT' WHERE status IN ('APPROVED', 'PAYMENT_LINK_SENT')"
            )
        )
        conn.execute(
            sa.text(
                "UPDATE membership_requests SET status = 'PAYMENT_SUBMITTED' "
                "WHERE status = 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION'"
            )
        )
        conn.execute(
            sa.text("UPDATE membership_requests SET status = 'APPROVED' WHERE status = 'ACTIVATED'")
        )
        conn.execute(
            sa.text("UPDATE payments SET payment_method = 'UPI_QR' WHERE payment_method = 'RAZORPAY'")
        )
        # Update default gym name branding to MD Fitness if still set to the previous name
        conn.execute(
            sa.text(
                "UPDATE gym_settings SET gym_name = 'MD Fitness', "
                "email = CASE WHEN email = 'hello@apexiron.gym' THEN 'hello@mdfitness.gym' ELSE email END "
                "WHERE gym_name = 'Apex Iron Gym'"
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("membership_requests") as batch_op:
        batch_op.drop_constraint("fk_mreq_approved_by_id", type_="foreignkey")
        batch_op.drop_constraint("fk_mreq_qr_sent_by_id", type_="foreignkey")
        batch_op.drop_index("ix_membership_requests_payment_reference")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("approved_by_id")
        batch_op.drop_column("admin_notes")
        batch_op.drop_column("proof_notes")
        batch_op.drop_column("proof_submitted_at")
        batch_op.drop_column("screenshot_mime")
        batch_op.drop_column("screenshot_path")
        batch_op.drop_column("payment_reference")
        batch_op.drop_column("upi_payee_snapshot")
        batch_op.drop_column("upi_id_snapshot")
        batch_op.drop_column("qr_snapshot_path")
        batch_op.drop_column("qr_sent_by_id")
        batch_op.drop_column("qr_sent_at")

    with op.batch_alter_table("gym_settings") as batch_op:
        batch_op.drop_column("upi_qr_updated_at")
        batch_op.drop_column("upi_qr_image_path")
        batch_op.drop_column("upi_payee_name")
        batch_op.drop_column("upi_id")
