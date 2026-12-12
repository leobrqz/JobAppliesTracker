"""Add captured job descriptions and application documents.

Revision ID: add_job_capture_docs
Revises: add_actions_contacts
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "add_job_capture_docs"
down_revision: Union[str, None] = "add_actions_contacts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("application") as batch_op:
        batch_op.add_column(sa.Column("job_description", sa.Text(), nullable=True))
    op.create_index("ix_application_url", "application", ["application_url"])

    op.create_table(
        "application_document",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("document_type", sa.String(50), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=True),
        sa.Column("content_type", sa.String(100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            name="fk_application_document_application_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_application_document_application_id",
        "application_document",
        ["application_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_application_document_application_id", table_name="application_document")
    op.drop_table("application_document")
    op.drop_index("ix_application_url", table_name="application")
    with op.batch_alter_table("application") as batch_op:
        batch_op.drop_column("job_description")
