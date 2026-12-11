import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def sqlite_db(tmp_path: Path) -> Path:
    """A migrated SQLite database seeded with the default platforms."""
    db_path = tmp_path / "test.db"
    result = subprocess.run(
        [sys.executable, "-m", "app.cli", "init"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return db_path


@pytest.fixture()
def cli(sqlite_db: Path):
    """Run the CLI against the test database and return the completed process."""

    def run(*args: str):
        return subprocess.run(
            [sys.executable, "-m", "app.cli", "--db", str(sqlite_db), *args],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
        )

    return run
