from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "sqlite:///./jobappliestracker.db"
SUPPORTED_SCHEME = "sqlite:///"


def normalize_database_url(url: str) -> str:
    """Return a SQLite URL from a path or a ``sqlite:///`` URL."""
    value = url.strip()
    if value.startswith(SUPPORTED_SCHEME):
        return value
    if "://" in value:
        raise ValueError(
            "JobAppliesTracker uses a local SQLite database; "
            "set DATABASE_URL to a sqlite:/// path"
        )
    return f"{SUPPORTED_SCHEME}{value}"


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
    def sqlite_path(self) -> Path | None:
        """Filesystem path of the SQLite database."""
        raw = self.database_url.split(SUPPORTED_SCHEME, 1)[-1].split("?", 1)[0]
        if raw in {"", ":memory:"}:
            return None
        return Path(raw).expanduser().resolve()

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
