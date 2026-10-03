"""Add an explicit unpaid public reservation state.

Revision ID: d7e18f4c2b90
Revises: c9f82d71a3e4
Create Date: 2026-10-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7e18f4c2b90"
down_revision: Union[str, Sequence[str], None] = "c9f82d71a3e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_ORDER_STATUS_CHECK = (
    "status IN ('PENDING_PAYMENT', 'RESERVATION', 'PENDING_REVIEW', "
    "'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED')"
)


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_order_status", type_="check")
        batch_op.create_check_constraint("ck_order_status", _ORDER_STATUS_CHECK)


def downgrade() -> None:
    bind = op.get_bind()
    has_active_reservations = bind.execute(
        sa.text("SELECT 1 FROM orders WHERE status = 'RESERVATION' LIMIT 1")
    ).first()
    if has_active_reservations:
        raise RuntimeError(
            "Cannot downgrade while RESERVATION orders exist; expire or resolve them first."
        )

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_order_status", type_="check")
        batch_op.create_check_constraint(
            "ck_order_status",
            "status IN ('PENDING_PAYMENT', 'PENDING_REVIEW', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED')",
        )
