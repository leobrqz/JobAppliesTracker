"""Add interview practice sessions."""
import sqlalchemy as sa
from alembic import op

revision = "career_sessions"
down_revision = "career_canvas"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "interview_session",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "application_id",
            sa.Integer(),
            sa.ForeignKey("application.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("role", sa.String(255), nullable=False, server_default=""),
        sa.Column("company", sa.String(255), nullable=False, server_default=""),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False, server_default="practice"),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_interview_session_application_id", "interview_session", ["application_id"])

    op.create_table(
        "interview_question",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("interview_session.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("topic", sa.String(120), nullable=False, server_default=""),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("guidance", sa.Text(), nullable=True),
        sa.Column("source", sa.String(32), nullable=False, server_default="offline"),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_interview_question_session_id", "interview_question", ["session_id"])

    op.create_table(
        "interview_answer",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "question_id",
            sa.Integer(),
            sa.ForeignKey("interview_question.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sqlite_autoincrement=True,
    )
    op.create_index(
        "ix_interview_answer_question_id",
        "interview_answer",
        ["question_id"],
        unique=True,
    )


def downgrade():
    op.drop_index("ix_interview_answer_question_id", table_name="interview_answer")
    op.drop_table("interview_answer")
    op.drop_index("ix_interview_question_session_id", table_name="interview_question")
    op.drop_table("interview_question")
    op.drop_index("ix_interview_session_application_id", table_name="interview_session")
    op.drop_table("interview_session")
