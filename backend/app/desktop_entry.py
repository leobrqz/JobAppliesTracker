"""Entry point for the bundled Windows backend executable.

``jat-backend.exe --init`` applies migrations and seeds default platforms.
Without arguments it starts the FastAPI server on loopback using
``JOBAPPLIES_HOST`` / ``JOBAPPLIES_PORT`` from the portable launcher.
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from pathlib import Path

_REVISION_RE = re.compile(r"^\s*revision(?::\s*str)?\s*=\s*[\"']([^\"']+)[\"']", re.MULTILINE)
_DOWN_RE = re.compile(r"^\s*down_revision(?::[^=]+)?\s*=\s*(.+)$", re.MULTILINE)


def _head_revision() -> str | None:
    versions_dir = Path(__file__).resolve().parent.parent / "alembic" / "versions"
    if not versions_dir.is_dir():
        return None
    revisions: set[str] = set()
    parents: set[str] = set()
    try:
        for path in sorted(versions_dir.glob("*.py")):
            text = path.read_text(encoding="utf-8", errors="replace")
            match = _REVISION_RE.search(text)
            if not match:
                return None
            revisions.add(match.group(1))
            down = _DOWN_RE.search(text)
            if down:
                for parent in re.findall(r"[\"']([^\"']+)[\"']", down.group(1)):
                    parents.add(parent)
    except OSError:
        return None
    heads = revisions - parents
    return next(iter(heads)) if len(heads) == 1 else None


def _fast_db_ready(sqlite_path: Path | None) -> bool:
    """True when the SQLite file is already at the migration head and seeded."""
    if sqlite_path is None or not sqlite_path.is_file():
        return False
    head = _head_revision()
    if head is None:
        return False
    try:
        connection = sqlite3.connect(str(sqlite_path), timeout=2)
        try:
            version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
            if not version or version[0] != head:
                return False
            templates = {row[0].casefold() for row in connection.execute("SELECT name FROM platform_template")}
            platforms = {row[0].casefold() for row in connection.execute("SELECT name FROM job_platform")}
            wanted = templates | {"direct"}
            return wanted.issubset(platforms)
        finally:
            connection.close()
    except sqlite3.Error:
        return False


def prepare_database() -> None:
    """Cheap migration/seed check for steady-state startups.

    Alembic, SQLAlchemy and the ORM are only imported when the database is new,
    behind the migration head or missing a seeded default platform.
    """
    from app.core.config import settings

    if _fast_db_ready(settings.sqlite_path):
        return
    init_database()


def init_database() -> int:
    from alembic import command
    from alembic.config import Config

    from app.core.config import BACKEND_DIR, settings
    from app.core.database import SessionLocal
    from app.services.job_platform import seed_default_platforms
    from app.services.resume import reconcile_pending_resume_deletions

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["db_url"] = settings.database_url
    command.upgrade(config, "head")

    reconcile_pending_resume_deletions()
    if settings.sqlite_path is not None:
        print(f"database: {settings.sqlite_path}", flush=True)
    else:
        print("database initialized", flush=True)
    with SessionLocal() as db:
        created = [platform.name for platform in seed_default_platforms(db)]
    print(f"seeded platforms: {', '.join(created) if created else 'none (already present)'}", flush=True)
    print("ready", flush=True)
    return 0


def serve() -> int:
    import uvicorn

    # Prepare the SQLite database in the same process before accepting
    # requests. Steady-state launches skip Alembic/SQLAlchemy imports entirely;
    # migrations and seeding still run whenever needed.
    prepare_database()

    from app.main import app

    host = os.environ.get("JOBAPPLIES_HOST", "127.0.0.1")
    port = int(os.environ.get("JOBAPPLIES_PORT", "43822"))
    uvicorn.run(app, host=host, port=port, log_level="info", access_log=False, proxy_headers=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jat-backend")
    parser.add_argument("--init", action="store_true", help="migrate and seed the database, then exit")
    args = parser.parse_args(argv)
    if args.init:
        return init_database()
    return serve()


if __name__ == "__main__":
    sys.exit(main())
