"""Record resume references with chat turns, without storing the source file."""
import sqlalchemy as sa
from alembic import op

revision = "chat_resumes"
down_revision = "add_assistant"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assistant_turn", sa.Column("attachments", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("assistant_turn", "attachments")
