import os
from pathlib import Path

from dotenv import load_dotenv

_data_dir = os.environ.get("JOBAPPLIES_DATA_DIR", "").strip()
_env_file = Path(_data_dir) / ".env" if _data_dir else Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_file, encoding="utf-8", override=True)

from logging.config import fileConfig

from alembic import context

from app.core.config import settings
from app.core.database import Base, build_engine
from app import models

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# A caller (the CLI) can point a migration run at another database without
# touching the process-wide settings: ``config.attributes["db_url"]`` or
# ``alembic -x db_url=...``.
db_url = (
    context.get_x_argument(as_dictionary=True).get("db_url")
    or config.attributes.get("db_url")
    or settings.database_url
)
config.set_main_option("sqlalchemy.url", db_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Batch table rebuilds must not cascade into child rows; see build_engine.
    migrated_engine = build_engine(db_url, foreign_keys=False)
    with migrated_engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=db_url.startswith("sqlite"),
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
