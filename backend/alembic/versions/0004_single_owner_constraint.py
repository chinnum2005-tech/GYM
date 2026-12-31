"""Enforce database-level single OWNER account constraint via partial unique index.

Revision ID: 0004_single_owner_constraint
Revises: 0003_security_hardening
Create Date: 2026-12-31 20:05:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0004_single_owner_constraint"
down_revision: Union[str, None] = "0003_security_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Safe pre-check for existing production databases: never drop/alter data silently.
    conn = op.get_bind()
    if not op.get_context().as_sql:
        owner_count = conn.execute(
            sa.text("SELECT COUNT(1) FROM users WHERE role = 'OWNER'")
        ).scalar() or 0
        if owner_count > 1:
            raise RuntimeError(
                f"Cannot apply uq_users_single_owner: found {owner_count} OWNER rows. "
                "Manually resolve duplicate OWNER accounts before running this migration."
            )

    op.create_index(
        "uq_users_single_owner",
        "users",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'OWNER'"),
        sqlite_where=sa.text("role = 'OWNER'"),
    )


def downgrade() -> None:
    op.drop_index("uq_users_single_owner", table_name="users")
