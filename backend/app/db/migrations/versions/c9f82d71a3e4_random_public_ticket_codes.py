"""Replace enumerable order IDs with random public ticket codes.

Revision ID: c9f82d71a3e4
Revises: a41cd72b8e59
Create Date: 2026-10-01
"""

from secrets import choice
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c9f82d71a3e4"
down_revision: Union[str, Sequence[str], None] = "a41cd72b8e59"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 16


def _new_code(used: set[str]) -> str:
    while True:
        code = "RS-" + "".join(choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
        if code not in used:
            used.add(code)
            return code


def upgrade() -> None:
    op.add_column("orders", sa.Column("public_code", sa.String(length=19), nullable=True))
    bind = op.get_bind()
    orders = sa.table("orders", sa.column("id", sa.Integer), sa.column("public_code", sa.String(length=19)))
    used: set[str] = set()
    order_ids = bind.execute(sa.select(orders.c.id).order_by(orders.c.id)).scalars().all()
    for order_id in order_ids:
        bind.execute(orders.update().where(orders.c.id == order_id).values(public_code=_new_code(used)))

    with op.batch_alter_table("orders") as batch_op:
        batch_op.alter_column("public_code", existing_type=sa.String(length=19), nullable=False)
    op.create_index("ix_orders_public_code", "orders", ["public_code"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_orders_public_code", table_name="orders")
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("public_code")
