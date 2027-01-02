"""Security audit schema fixes: TOTP replay counter and request-based coupon redemptions.

Revision ID: 0008_security_audit
Revises: 0007_md_fitness_pricing
Create Date: 2027-01-02 09:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_security_audit"
down_revision: Union[str, None] = "0007_md_fitness_pricing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("totp_last_counter", sa.Integer(), nullable=True))
    with op.batch_alter_table("coupon_redemptions") as batch_op:
        batch_op.alter_column("registration_id", existing_type=sa.Uuid(), nullable=True)


def downgrade() -> None:
    # coupon_redemptions.registration_id stays nullable: restoring NOT NULL would require
    # deleting redemption history recorded since the upgrade.
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("totp_last_counter")
