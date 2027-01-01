"""Mark existing users as email-verified and index active OTP lookups.

Revision ID: 0006_email_verification_backfill
Revises: 0005_manual_upi_qr_payments
Create Date: 2027-01-01 20:25:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0006_email_verification_backfill"
down_revision: Union[str, None] = "0005_manual_upi_qr_payments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Non-destructive backfill: treat all pre-existing users as email-verified
    # so they are not locked out when login enforces email verification.
    op.execute(sa.text("UPDATE users SET is_email_verified = TRUE WHERE is_email_verified = FALSE"))
    op.create_index(
        "ix_otp_active_lookup",
        "otp_codes",
        ["target", "purpose", "consumed_at"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_otp_active_lookup", table_name="otp_codes", if_exists=True)
