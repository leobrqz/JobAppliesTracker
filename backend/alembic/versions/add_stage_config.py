"""Add configurable pipeline stages.

The six default stages are seeded so existing applications and history keep
working unchanged. Renaming a stage later rewrites the name on those rows;
deleting a stage that is still referenced is refused.

Revision ID: add_stage_config
Revises: add_work_mode
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "add_stage_config"
down_revision: Union[str, None] = "add_work_mode"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_STAGES = ("application", "screening", "interview", "assessment", "offer", "closed")


def upgrade() -> None:
    op.create_table(
        "stage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    stage_table = sa.table("stage", sa.column("name", sa.String), sa.column("position", sa.Integer))
    op.bulk_insert(
        stage_table,
        [{"name": name, "position": index} for index, name in enumerate(DEFAULT_STAGES)],
    )


def downgrade() -> None:
    op.drop_table("stage")
