"""Persist chat metadata, optimistic draft revisions and canvas history."""
from alembic import op
import sqlalchemy as sa

revision = "career_canvas"
down_revision = "chat_resumes"
branch_labels = depends_on = None


def upgrade():
    op.add_column("assistant_turn", sa.Column("extra", sa.JSON()))
    op.add_column("assistant_turn", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_table("assistant_conversation",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("title", sa.String(120)),
                    sa.Column("pinned", sa.Boolean(), nullable=False, server_default="0"),
                    sa.Column("parent", sa.String(36)))
    op.create_table("canvas_version",
                    sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("document_id", sa.String(36), nullable=False, index=True),
                    sa.Column("name", sa.String(160), nullable=False),
                    sa.Column("payload", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table("canvas_version")
    op.drop_table("assistant_conversation")
    op.drop_column("assistant_turn", "version")
    op.drop_column("assistant_turn", "extra")
