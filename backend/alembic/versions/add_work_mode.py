"""Add work_mode (modalidade) to application.

Nullable column: existing rows keep their data and simply have no work mode
until they are edited, so upgrading an installation never rewrites or drops
anything.

Revision ID: add_work_mode
Revises: add_profile_cert_courses
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "add_work_mode"
down_revision: Union[str, None] = "add_profile_cert_courses"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("application") as batch_op:
        batch_op.add_column(sa.Column("work_mode", sa.String(20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("application") as batch_op:
        batch_op.drop_column("work_mode")
