"""Track the current order claiming each raffle number.

Revision ID: 5a6a8f72c19d
Revises: 24fd2ccaeadf
Create Date: 2026-09-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5a6a8f72c19d"
down_revision: Union[str, Sequence[str], None] = "24fd2ccaeadf"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()

    # Existing PENDING_PAYMENT number states were used after receipt upload;
    # RESERVED is now the single non-sold claimed state.
    connection.execute(
        sa.text("UPDATE raffle_numbers SET status = 'RESERVED' WHERE status = 'PENDING_PAYMENT'")
    )

    order_items = sa.table(
        "order_items",
        sa.column("order_id", sa.Integer),
        sa.column("raffle_number_id", sa.Integer),
    )
    orders = sa.table(
        "orders",
        sa.column("id", sa.Integer),
        sa.column("status", sa.String),
    )
    claims = connection.execute(
        sa.select(order_items.c.raffle_number_id, order_items.c.order_id)
        .select_from(order_items.join(orders, order_items.c.order_id == orders.c.id))
        .where(orders.c.status.in_(["PENDING_PAYMENT", "PENDING_REVIEW", "APPROVED"]))
    ).all()
    claims_by_number: dict[int, set[int]] = {}
    for number_id, order_id in claims:
        claims_by_number.setdefault(number_id, set()).add(order_id)

    with op.batch_alter_table("raffle_numbers") as batch_op:
        batch_op.add_column(sa.Column("current_order_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_raffle_numbers_current_order_id_orders",
            "orders",
            ["current_order_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_raffle_numbers_current_order_id", ["current_order_id"])
        batch_op.create_check_constraint(
            "ck_raffle_number_status",
            "status IN ('AVAILABLE', 'RESERVED', 'SOLD')",
        )

    raffle_numbers = sa.table(
        "raffle_numbers",
        sa.column("id", sa.Integer),
        sa.column("current_order_id", sa.Integer),
    )
    for number_id, order_ids in claims_by_number.items():
        # Do not pick a winner if legacy data already has conflicting active claims.
        if len(order_ids) == 1:
            connection.execute(
                raffle_numbers.update()
                .where(raffle_numbers.c.id == number_id)
                .values(current_order_id=next(iter(order_ids)))
            )

    with op.batch_alter_table("order_items") as batch_op:
        batch_op.create_unique_constraint(
            "uix_order_item_number", ["order_id", "raffle_number_id"]
        )

    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("public_token_hash", sa.String(length=64), nullable=True))
        batch_op.create_check_constraint(
            "ck_order_status",
            "status IN ('PENDING_PAYMENT', 'PENDING_REVIEW', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED')",
        )
        batch_op.create_index("ix_orders_raffle_status_expiry", ["raffle_id", "status", "expires_at"])


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_index("ix_orders_raffle_status_expiry")
        batch_op.drop_constraint("ck_order_status", type_="check")
        batch_op.drop_column("public_token_hash")

    with op.batch_alter_table("order_items") as batch_op:
        batch_op.drop_constraint("uix_order_item_number", type_="unique")

    with op.batch_alter_table("raffle_numbers") as batch_op:
        batch_op.drop_constraint("ck_raffle_number_status", type_="check")
        batch_op.drop_index("ix_raffle_numbers_current_order_id")
        batch_op.drop_constraint(
            "fk_raffle_numbers_current_order_id_orders", type_="foreignkey"
        )
        batch_op.drop_column("current_order_id")
