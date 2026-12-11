import json
from pathlib import Path

import pytest


def test_full_cli_flow(cli, sqlite_db: Path):
    created = cli(
        "add",
        "--role",
        "Backend Developer",
        "--company",
        "Acme",
        "--mode",
        "remoto",
        "--regime",
        "CLT",
        "--applied",
        "2026-01-05",
        "--salary",
        "8500",
        "--currency",
        "brl",
        "--period",
        "monthly",
        "--json",
    )
    assert created.returncode == 0, created.stderr
    application = json.loads(created.stdout)
    assert application["work_mode"] == "remote"
    assert application["salary_currency"] == "BRL"
    assert application["stage"] == "application"

    listing = cli("list", "--q", "acme", "--json")
    assert listing.returncode == 0, listing.stderr
    assert [row["id"] for row in json.loads(listing.stdout)] == [application["id"]]

    moved = cli("move", str(application["id"]), "interview", "--note", "call booked", "--json")
    assert moved.returncode == 0, moved.stderr
    assert json.loads(moved.stdout)["stage"] == "interview"

    shown = cli("show", str(application["id"]), "--json")
    payload = json.loads(shown.stdout)
    assert [entry["stage"] for entry in payload["history"]] == ["application", "interview"]
    assert payload["history"][-1]["notes"] == "call booked"

    stages = json.loads(cli("stages", "--json").stdout)
    counts = {row["name"]: row["count"] for row in stages}
    assert counts["interview"] == 1
    assert counts["application"] == 0

    edited = cli("edit", str(application["id"]), "--status", "in_progress", "--mode", "hibrido", "--json")
    assert json.loads(edited.stdout)["work_mode"] == "hybrid"
    assert json.loads(edited.stdout)["status"] == "in_progress"

    exported = sqlite_db.parent / "applications.csv"
    result = cli("export", "--out", str(exported))
    assert result.returncode == 0, result.stderr
    lines = exported.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("id,company,job_title")
    assert "Acme" in lines[1]

    archived = cli("archive", str(application["id"]), "--json")
    assert json.loads(archived.stdout)["archived"] is True
    assert json.loads(cli("list", "--json").stdout) == []
    assert len(json.loads(cli("list", "--archived", "--json").stdout)) == 1


def test_cli_rejects_bad_values(cli):
    invalid_mode = cli("add", "--role", "X", "--mode", "baguncado")
    assert invalid_mode.returncode == 1
    assert "work_mode" in invalid_mode.stderr

    no_currency = cli("add", "--role", "X", "--salary", "100")
    assert no_currency.returncode == 1
    assert "salary_currency" in no_currency.stderr

    missing = cli("show", "999", "--json")
    assert missing.returncode == 1
    assert json.loads(missing.stdout)["error"] == "application 999 not found"

    without_confirmation = cli("rm", "1")
    assert without_confirmation.returncode == 2


def test_search_ignores_accents_and_case(cli):
    cli("add", "--role", "Pessoa Desenvolvedora", "--company", "São Paulo Tech")
    cli("add", "--role", "Designer", "--company", "Globex")
    found = json.loads(cli("list", "--q", "sao paulo", "--json").stdout)
    assert len(found) == 1
    assert found[0]["company"] == "São Paulo Tech"


def test_backup_and_migrate_to_sqlite(cli, sqlite_db: Path, tmp_path: Path):
    cli("add", "--role", "Analista", "--company", "Initech", "--mode", "presencial")

    backup = tmp_path / "backup.db"
    result = cli("db", "backup", "--out", str(backup), "--json")
    assert result.returncode == 0, result.stderr
    assert backup.exists()

    target = tmp_path / "copy.db"
    copied = cli("db", "migrate-to-sqlite", "--target", str(target), "--json")
    assert copied.returncode == 0, copied.stderr
    report = json.loads(copied.stdout)
    assert report["tables"]["application"] == 1
    assert report["tables"]["application_history"] == 1

    copied_list = cli("--db", str(target), "list", "--json")
    rows = json.loads(copied_list.stdout)
    assert len(rows) == 1
    assert rows[0]["company"] == "Initech"
    assert rows[0]["work_mode"] == "onsite"


def test_init_is_idempotent(cli, sqlite_db: Path):
    import sqlite3

    result = cli("init")
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(sqlite_db) as connection:
        platforms = connection.execute("SELECT COUNT(*) FROM job_platform").fetchone()[0]
        templates = connection.execute("SELECT COUNT(*) FROM platform_template").fetchone()[0]
    assert platforms == 6
    assert templates == 5
