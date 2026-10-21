"""Move active order deadlines from the former draw close.

Revision ID: b81fe9206d14
Revises: d7e18f4c2b90
Create Date: 2026-10-21
"""

from datetime import datetime, timedelta, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.config import settings


revision: str = "b81fe9206d14"
down_revision: Union[str, Sequence[str], None] = "d7e18f4c2b90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# America/Bogota is UTC-5. The configured draw date is inclusive, so the old
# exclusive close was local midnight on Nov 6 and the new close is Nov 13.
_OLD_DRAW_CLOSE = datetime(2026, 11, 6, 5, tzinfo=timezone.utc)
_NEW_DRAW_CLOSE = datetime(2026, 11, 13, 5, tzinfo=timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def upgrade() -> None:
    op.create_table(
        "raffle_draw_deadline_adjustments",
        sa.Column("order_id", sa.Integer(), primary_key=True),
        sa.Column("status_at_adjustment", sa.String(length=32), nullable=False),
        sa.Column("deadline_column", sa.String(length=32), nullable=False),
        sa.Column("previous_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("new_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("adjusted_at", sa.DateTime(timezone=True), nullable=False),
    )

    bind = op.get_bind()
    now = datetime.now(timezone.utc)
    if _OLD_DRAW_CLOSE <= now:
        return

    orders = sa.table(
        "orders",
        sa.column("id", sa.Integer()),
        sa.column("status", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("expires_at", sa.DateTime(timezone=True)),
        sa.column("payment_review_expires_at", sa.DateTime(timezone=True)),
    )
    numbers = sa.table(
        "raffle_numbers",
        sa.column("status", sa.String()),
        sa.column("reserved_until", sa.DateTime(timezone=True)),
        sa.column("current_order_id", sa.Integer()),
    )
    receipts = sa.table(
        "payment_receipts",
        sa.column("order_id", sa.Integer()),
        sa.column("uploaded_at", sa.DateTime(timezone=True)),
    )
    adjustments = sa.table(
        "raffle_draw_deadline_adjustments",
        sa.column("order_id", sa.Integer()),
        sa.column("status_at_adjustment", sa.String()),
        sa.column("deadline_column", sa.String()),
        sa.column("previous_deadline", sa.DateTime(timezone=True)),
        sa.column("new_deadline", sa.DateTime(timezone=True)),
        sa.column("adjusted_at", sa.DateTime(timezone=True)),
    )

    active_reservations = bind.execute(
        sa.select(orders.c.id, orders.c.status, orders.c.expires_at)
        .where(
            orders.c.status == "RESERVATION",
            orders.c.expires_at == _OLD_DRAW_CLOSE,
            orders.c.expires_at > now,
        )
        .with_for_update()
    ).all()
    for order_id, status, old_deadline in active_reservations:
        _adjust_deadline(
            bind,
            orders,
            adjustments,
            order_id=order_id,
            status=status,
            column=orders.c.expires_at,
            numbers=numbers,
            old_deadline=old_deadline,
            new_deadline=_NEW_DRAW_CLOSE,
            now=now,
        )

    pending_payment_orders = bind.execute(
        sa.select(orders.c.id, orders.c.status, orders.c.created_at, orders.c.expires_at)
        .where(
            orders.c.status == "PENDING_PAYMENT",
            orders.c.expires_at == _OLD_DRAW_CLOSE,
            orders.c.expires_at > now,
        )
        .with_for_update()
    ).all()
    for order_id, status, created_at, old_deadline in pending_payment_orders:
        individual_deadline = _as_utc(created_at) + timedelta(minutes=settings.RESERVATION_EXPIRE_MINUTES)
        new_deadline = min(individual_deadline, _NEW_DRAW_CLOSE)
        if new_deadline > _OLD_DRAW_CLOSE:
            _adjust_deadline(
                bind,
                orders,
                adjustments,
                order_id=order_id,
                status=status,
                column=orders.c.expires_at,
                numbers=numbers,
                old_deadline=old_deadline,
                new_deadline=new_deadline,
                now=now,
            )

    pending_review_orders = bind.execute(
        sa.select(
            orders.c.id,
            orders.c.status,
            orders.c.payment_review_expires_at,
            receipts.c.uploaded_at,
            orders.c.updated_at,
        )
        .select_from(orders.join(receipts, receipts.c.order_id == orders.c.id))
        .where(
            orders.c.status == "PENDING_REVIEW",
            orders.c.payment_review_expires_at == _OLD_DRAW_CLOSE,
            orders.c.payment_review_expires_at > now,
        )
        .with_for_update(of=orders)
    ).all()
    for order_id, status, old_deadline, uploaded_at, updated_at in pending_review_orders:
        submitted_at = _as_utc(uploaded_at or updated_at)
        individual_deadline = submitted_at + timedelta(hours=settings.PAYMENT_REVIEW_HOURS)
        new_deadline = min(individual_deadline, _NEW_DRAW_CLOSE)
        # Preserve review periods that naturally ended at or before the old close.
        if submitted_at >= _OLD_DRAW_CLOSE or new_deadline <= _OLD_DRAW_CLOSE:
            continue
        _adjust_deadline(
            bind,
            orders,
            adjustments,
            order_id=order_id,
            status=status,
            column=orders.c.payment_review_expires_at,
            numbers=numbers,
            old_deadline=old_deadline,
            new_deadline=new_deadline,
            now=now,
        )


def _adjust_deadline(
    bind: sa.Connection,
    orders: sa.Table,
    adjustments: sa.Table,
    *,
    order_id: int,
    status: str,
    column: sa.Column,
    numbers: sa.Table,
    old_deadline: datetime,
    new_deadline: datetime,
    now: datetime,
) -> None:
    changed = bind.execute(
        orders.update()
        .where(
            orders.c.id == order_id,
            orders.c.status == status,
            column == old_deadline,
            column > now,
        )
        .values({column.name: new_deadline})
    )
    if changed.rowcount != 1:
        return
    if column.name == "expires_at":
        bind.execute(
            numbers.update()
            .where(
                numbers.c.current_order_id == order_id,
                numbers.c.status == "RESERVED",
                numbers.c.reserved_until == old_deadline,
            )
            .values(reserved_until=new_deadline)
        )
    bind.execute(
        adjustments.insert().values(
            order_id=order_id,
            status_at_adjustment=status,
            deadline_column=column.name,
            previous_deadline=old_deadline,
            new_deadline=new_deadline,
            adjusted_at=now,
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    orders = sa.table(
        "orders",
        sa.column("id", sa.Integer()),
        sa.column("status", sa.String()),
        sa.column("expires_at", sa.DateTime(timezone=True)),
        sa.column("payment_review_expires_at", sa.DateTime(timezone=True)),
    )
    numbers = sa.table(
        "raffle_numbers",
        sa.column("status", sa.String()),
        sa.column("reserved_until", sa.DateTime(timezone=True)),
        sa.column("current_order_id", sa.Integer()),
    )
    adjustments = sa.table(
        "raffle_draw_deadline_adjustments",
        sa.column("order_id", sa.Integer()),
        sa.column("status_at_adjustment", sa.String()),
        sa.column("deadline_column", sa.String()),
        sa.column("previous_deadline", sa.DateTime(timezone=True)),
        sa.column("new_deadline", sa.DateTime(timezone=True)),
    )
    for order_id, status, column_name, previous_deadline, new_deadline in bind.execute(
        sa.select(
            adjustments.c.order_id,
            adjustments.c.status_at_adjustment,
            adjustments.c.deadline_column,
            adjustments.c.previous_deadline,
            adjustments.c.new_deadline,
        )
    ):
        if column_name not in {"expires_at", "payment_review_expires_at"}:
            continue
        column = getattr(orders.c, column_name)
        changed = bind.execute(
            orders.update()
            .where(
                orders.c.id == order_id,
                orders.c.status == status,
                column == new_deadline,
            )
            .values({column_name: previous_deadline})
        )
        if changed.rowcount != 1:
            continue
        if column_name == "expires_at":
            bind.execute(
                numbers.update()
                .where(
                    numbers.c.current_order_id == order_id,
                    numbers.c.status == "RESERVED",
                    numbers.c.reserved_until == new_deadline,
                )
                .values(reserved_until=previous_deadline)
            )
    op.drop_table("raffle_draw_deadline_adjustments")
