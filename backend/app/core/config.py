from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "sqlite:///./jobappliestracker.db"


def normalize_database_url(url: str) -> str:
    """Normalize legacy and shorthand URLs so SQLAlchemy picks the right driver.

    - ``postgres://`` (Heroku style) becomes ``postgresql://``
    - ``postgresql://`` selects the psycopg2 driver explicitly
    - a bare path or file name becomes a SQLite URL
    """
    value = url.strip()
    if value.startswith("postgres://"):
        value = value.replace("postgres://", "postgresql://", 1)
    # SQLAlchemy 2.1 defaults a bare postgresql:// URL to psycopg 3. Existing
    # installations (and this project's optional extra) use psycopg2, so make
    # the driver explicit. Use postgresql+psycopg:// to opt into psycopg 3.
    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+psycopg2://", 1)
    if "://" in value:
        return value
    return f"sqlite:///{value}"


class Settings(BaseSettings):
    DATABASE_URL: str = DEFAULT_DATABASE_URL
    STORAGE_DIR: str = "./storage"
    CORS_ORIGINS: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> str:
        return normalize_database_url(self.DATABASE_URL)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def sqlite_path(self) -> Path | None:
        """Filesystem path of the SQLite database, when one is configured."""
        if not self.is_sqlite:
            return None
        raw = self.database_url.split("sqlite:///", 1)[-1].split("?", 1)[0]
        if raw in {"", ":memory:"}:
            return None
        return Path(raw).expanduser().resolve()

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
