"""Set a deadline for administrative payment review.

Revision ID: a41cd72b8e59
Revises: 72b8c1d4a963
Create Date: 2026-10-01
"""

from datetime import datetime, timedelta, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a41cd72b8e59"
down_revision: Union[str, Sequence[str], None] = "72b8c1d4a963"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("payment_review_expires_at", sa.DateTime(timezone=True), nullable=True))
    bind = op.get_bind()
    orders = sa.table(
        "orders",
        sa.column("id", sa.Integer),
        sa.column("status", sa.String),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("payment_review_expires_at", sa.DateTime(timezone=True)),
    )
    receipts = sa.table(
        "payment_receipts",
        sa.column("order_id", sa.Integer),
        sa.column("uploaded_at", sa.DateTime(timezone=True)),
    )
    review_orders = bind.execute(
        sa.select(
            orders.c.id,
            sa.func.coalesce(receipts.c.uploaded_at, orders.c.updated_at),
        )
        .select_from(orders.outerjoin(receipts, receipts.c.order_id == orders.c.id))
        .where(orders.c.status == "PENDING_REVIEW")
    ).all()
    for order_id, submitted_at in review_orders:
        if submitted_at.tzinfo is None:
            submitted_at = submitted_at.replace(tzinfo=timezone.utc)
        else:
            submitted_at = submitted_at.astimezone(timezone.utc)
        bind.execute(
            orders.update()
            .where(orders.c.id == order_id)
            .values(payment_review_expires_at=submitted_at + timedelta(hours=24))
        )
    op.create_index(
        "ix_orders_raffle_status_review_expiry",
        "orders",
        ["raffle_id", "status", "payment_review_expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_orders_raffle_status_review_expiry", table_name="orders")
    op.drop_column("orders", "payment_review_expires_at")
