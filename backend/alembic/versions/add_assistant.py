"""Profile knowledge and assistant history."""
import sqlalchemy as sa
from alembic import op

revision = "add_assistant"
down_revision = "add_job_capture_docs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "profile_memory",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sqlite_autoincrement=True,
    )
    op.create_table(
        "assistant_turn",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thread", sa.String(36), nullable=False, index=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(160)),
        sa.Column("proposal", sa.JSON()),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sqlite_autoincrement=True,
    )


def downgrade():
    op.drop_table("assistant_turn")
    op.drop_table("profile_memory")
