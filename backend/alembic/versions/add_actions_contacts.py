"""Add job actions (deadlines, reminders, checklists) and contacts.

Revision ID: add_actions_contacts
Revises: add_stage_config
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "add_actions_contacts"
down_revision: Union[str, None] = "add_stage_config"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "contact",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("role", sa.String(120), nullable=True),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("linkedin_url", sa.String(500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            name="fk_contact_application_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_contact_application_id", "contact", ["application_id"])

    op.create_table(
        "action",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("contact_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default=sa.text("'open'"), nullable=False),
        sa.Column("priority", sa.String(20), server_default=sa.text("'medium'"), nullable=False),
        sa.Column("due_at", sa.TIMESTAMP(), nullable=True),
        sa.Column("remind_at", sa.TIMESTAMP(), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            name="fk_action_application_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contact.id"],
            name="fk_action_contact_id",
            ondelete="SET NULL",
        ),
    )
    op.create_index("ix_action_application_id", "action", ["application_id"])
    op.create_index("ix_action_contact_id", "action", ["contact_id"])
    op.create_index("ix_action_status_due_at", "action", ["status", "due_at"])

    op.create_table(
        "action_checklist_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("done", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("position", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["action.id"],
            name="fk_action_checklist_item_action_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_action_checklist_item_action_id",
        "action_checklist_item",
        ["action_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_action_checklist_item_action_id", table_name="action_checklist_item")
    op.drop_table("action_checklist_item")
    op.drop_index("ix_action_status_due_at", table_name="action")
    op.drop_index("ix_action_contact_id", table_name="action")
    op.drop_index("ix_action_application_id", table_name="action")
    op.drop_table("action")
    op.drop_index("ix_contact_application_id", table_name="contact")
    op.drop_table("contact")
