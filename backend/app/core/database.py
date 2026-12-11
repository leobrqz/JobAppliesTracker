from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def build_engine(url: str, *, foreign_keys: bool = True) -> Engine:
    """Create a SQLite engine.

    The same connection is reused by FastAPI's threadpool, so
    ``check_same_thread`` is disabled and foreign keys are enforced for every
    connection (SQLite disables them by default).

    Alembic builds its connection with ``foreign_keys=False``: SQLite batch
    migrations recreate a table by dropping the original one, and with foreign
    keys enabled that drop cascades into child rows (stage history,
    appointments).
    """
    if not url.startswith("sqlite:///"):
        raise ValueError("JobAppliesTracker only supports SQLite databases")
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _set_sqlite_foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys else 'OFF'}")
        cursor.close()

    return engine


engine = build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
