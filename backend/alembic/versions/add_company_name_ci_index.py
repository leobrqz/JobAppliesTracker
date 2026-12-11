"""Add case-insensitive unique index on company.name."""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "add_company_name_ci_index"
down_revision: Union[str, None] = "a7b3e1f24c90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_company_name_ci ON company (LOWER(name))")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_company_name_ci")
