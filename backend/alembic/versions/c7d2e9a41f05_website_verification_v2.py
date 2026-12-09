"""website verification 2.0: review reason, quality, opportunity, manual verdict

Additive only: new nullable columns, nothing dropped or renamed.

Revision ID: c7d2e9a41f05
Revises: bb516445591b
Create Date: 2026-10-17 03:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c7d2e9a41f05"
down_revision: Union[str, Sequence[str], None] = "bb516445591b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = [
    ("website_reason", sa.String(length=30)),
    ("website_quality", sa.JSON()),
    ("opportunity_type", sa.String(length=20)),
    ("manual_verdict", sa.String(length=20)),
    ("manual_url", sa.String(length=500)),
    ("manual_source", sa.String(length=30)),
    ("manual_note", sa.Text()),
    ("manual_at", sa.DateTime(timezone=True)),
    ("rejected_domains", sa.JSON()),
]


def upgrade() -> None:
    with op.batch_alter_table("businesses") as batch:
        for name, type_ in _COLUMNS:
            batch.add_column(sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("businesses") as batch:
        for name, _ in reversed(_COLUMNS):
            batch.drop_column(name)
