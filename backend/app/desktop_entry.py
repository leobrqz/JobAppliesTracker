"""Entry point for the bundled Windows backend executable.

``jat-backend.exe --init`` applies migrations and seeds default platforms.
Without arguments it starts the FastAPI server on loopback using
``JOBAPPLIES_HOST`` / ``JOBAPPLIES_PORT`` from the portable launcher.
"""

from __future__ import annotations

import argparse
import os
import sys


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
