from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE_FILE = BACKEND_DIR / "jobappliestracker.db"
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_DATABASE_FILE.as_posix()}"
SUPPORTED_SCHEME = "sqlite:///"


def normalize_database_url(url: str) -> str:
    """Return an absolute SQLite URL from a path or ``sqlite:///`` URL.

    Relative paths from the environment or ``.env`` are resolved against the
    backend directory, so the web UI, the CLI and the MCP server always open
    the same file regardless of the working directory they were started from.
    """
    value = url.strip()
    if "://" in value and not value.startswith(SUPPORTED_SCHEME):
        raise ValueError(
            "JobAppliesTracker uses a local SQLite database; "
            "set DATABASE_URL to a sqlite:/// path"
        )

    raw = value[len(SUPPORTED_SCHEME):] if value.startswith(SUPPORTED_SCHEME) else value
    if raw in {"", ":memory:"}:
        return f"{SUPPORTED_SCHEME}{raw}" if raw else SUPPORTED_SCHEME.rstrip("/")
    if raw.startswith("file:"):
        return value

    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return f"{SUPPORTED_SCHEME}{path.resolve().as_posix()}"


class Settings(BaseSettings):
    DATABASE_URL: str = DEFAULT_DATABASE_URL
    STORAGE_DIR: str = "./storage"
    OPENAI_API_KEY: SecretStr = SecretStr("")
    ANTHROPIC_API_KEY: SecretStr = SecretStr("")
    OPENAI_MODEL: str = "gpt-5.4-mini"
    ANTHROPIC_MODEL: str = "claude-sonnet-4-6"
    CODEX_ENABLED: bool = True
    CODEX_EXECUTABLE: str = ""
    CODEX_MODEL: str = ""
    CORS_ORIGINS: str = "http://localhost:3000"
    # Extra Host values accepted for browser writes (loopback is always allowed).
    # Needed only when serving the app behind a hostname not present in CORS_ORIGINS.
    TRUSTED_HOSTS: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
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
    def storage_path(self) -> Path:
        """Canonical absolute storage directory; relative values start at backend/."""
        path = Path(self.STORAGE_DIR).expanduser()
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path.resolve()

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        return [host.strip().lower() for host in self.TRUSTED_HOSTS.split(",") if host.strip()]


settings = Settings()
