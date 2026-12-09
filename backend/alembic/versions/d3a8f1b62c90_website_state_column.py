"""stored website display state for filtering

Additive only.

Revision ID: d3a8f1b62c90
Revises: c7d2e9a41f05
Create Date: 2026-10-17 03:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d3a8f1b62c90"
down_revision: Union[str, Sequence[str], None] = "c7d2e9a41f05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("businesses") as batch:
        batch.add_column(sa.Column("website_state", sa.String(length=20), nullable=True))
        batch.create_index("ix_businesses_website_state", ["website_state"])


def downgrade() -> None:
    with op.batch_alter_table("businesses") as batch:
        batch.drop_index("ix_businesses_website_state")
        batch.drop_column("website_state")
