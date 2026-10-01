"""Constrain administrator roles and index audit history.

Revision ID: 3f7a91c4d2e8
Revises: 8c4d2e6f9a10
Create Date: 2026-09-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3f7a91c4d2e8"
down_revision: Union[str, Sequence[str], None] = "8c4d2e6f9a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()
    invalid_roles = connection.execute(
        sa.text("SELECT id FROM admin_users WHERE role NOT IN ('SUPER_ADMIN', 'ADMIN') LIMIT 1")
    ).first()
    if invalid_roles:
        raise RuntimeError("Cannot constrain administrator roles while unsupported roles exist")
    with op.batch_alter_table("admin_users") as batch_op:
        batch_op.create_check_constraint("ck_admin_user_role", "role IN ('SUPER_ADMIN', 'ADMIN')")
    op.create_index("ix_audit_logs_created_id", "audit_logs", ["created_at", "id"], unique=False)
    op.create_index("ix_audit_logs_admin_created", "audit_logs", ["admin_id", "created_at", "id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_audit_logs_admin_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_id", table_name="audit_logs")
    with op.batch_alter_table("admin_users") as batch_op:
        batch_op.drop_constraint("ck_admin_user_role", type_="check")
