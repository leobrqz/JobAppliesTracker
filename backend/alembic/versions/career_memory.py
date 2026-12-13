"""Persist locally cached memory embeddings, suggestions and preferences."""
from alembic import op
import sqlalchemy as sa

revision = "career_memory"
down_revision = "career_sessions"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "memory_index",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "memory_id",
            sa.Integer(),
            sa.ForeignKey("profile_memory.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("vector", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_memory_index_memory_id", "memory_index", ["memory_id"], unique=True
    )

    op.create_table(
        "memory_suggestion",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False, server_default="chat"),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("origin_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column(
            "memory_id",
            sa.Integer(),
            sa.ForeignKey("profile_memory.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "memory_preference",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("memory_preference")
    op.drop_table("memory_suggestion")
    op.drop_index("ix_memory_index_memory_id", table_name="memory_index")
    op.drop_table("memory_index")
