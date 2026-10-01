"""Add persistent admin sessions and record manual sales.

Revision ID: 8c4d2e6f9a10
Revises: 5a6a8f72c19d
Create Date: 2026-09-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8c4d2e6f9a10"
down_revision: Union[str, Sequence[str], None] = "5a6a8f72c19d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("admin_users") as batch_op:
        batch_op.add_column(sa.Column("display_name", sa.String(length=120), nullable=False, server_default=""))
    op.execute("UPDATE admin_users SET display_name = email WHERE display_name = ''")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("sale_type", sa.String(length=16), nullable=False, server_default="PUBLIC"))
        batch_op.add_column(sa.Column("payment_method", sa.String(length=16), nullable=False, server_default="DAVIPLATA"))
        batch_op.add_column(sa.Column("created_by_admin_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_orders_created_by_admin_id_admin_users",
            "admin_users",
            ["created_by_admin_id"],
            ["id"],
        )
        batch_op.create_check_constraint("ck_order_sale_type", "sale_type IN ('PUBLIC', 'MANUAL')")
        batch_op.create_check_constraint("ck_order_payment_method", "payment_method IN ('DAVIPLATA', 'CASH')")

    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["admin_id"], ["admin_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_admin_sessions_id", "admin_sessions", ["id"], unique=False)
    op.create_index("ix_admin_sessions_admin_expiry", "admin_sessions", ["admin_id", "expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_admin_sessions_admin_expiry", table_name="admin_sessions")
    op.drop_index("ix_admin_sessions_id", table_name="admin_sessions")
    op.drop_table("admin_sessions")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_order_payment_method", type_="check")
        batch_op.drop_constraint("ck_order_sale_type", type_="check")
        batch_op.drop_constraint("fk_orders_created_by_admin_id_admin_users", type_="foreignkey")
        batch_op.drop_column("created_by_admin_id")
        batch_op.drop_column("payment_method")
        batch_op.drop_column("sale_type")

    with op.batch_alter_table("admin_users") as batch_op:
        batch_op.drop_column("display_name")
