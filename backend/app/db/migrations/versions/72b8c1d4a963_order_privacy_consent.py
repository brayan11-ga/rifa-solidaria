"""Record affirmative privacy authorization for public orders.

Revision ID: 72b8c1d4a963
Revises: 3f7a91c4d2e8
Create Date: 2026-10-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "72b8c1d4a963"
down_revision: Union[str, Sequence[str], None] = "3f7a91c4d2e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("privacy_consent_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("privacy_policy_version", sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("privacy_policy_version")
        batch_op.drop_column("privacy_consent_at")
