import base64
import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.job_platform import JobPlatform

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    engine = build_engine(f"sqlite:///{tmp_path / 'review.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        db.add(JobPlatform(name="Direct", registered_at=datetime(2026, 1, 1)))
        db.commit()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def _create(client: TestClient, **overrides) -> dict:
    payload = {
        "platform_id": 1,
        "job_title": "Backend Developer",
        "company": "Acme",
        "current_stage": "application",
        "status": "active",
        "applied_at": "2026-01-05",
    }
    payload.update(overrides)
    response = client.post("/api/applications/", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _run_cli(db_path: Path, cwd: Path, *args: str):
    result = subprocess.run(
        [sys.executable, "-m", "app.cli", "--db", str(db_path), *args],
        cwd=cwd,
        env={
            **os.environ,
            "PYTHONPATH": str(BACKEND_DIR),
            "DATABASE_URL": f"sqlite:///{db_path}",
            "STORAGE_DIR": str(db_path.parent / "storage"),
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    return result


def test_cgnat_and_dns_rebinding_are_blocked(monkeypatch):
    from fastapi import HTTPException
    from app.services import job_capture

    assert job_capture._is_blocked_ip("100.100.100.200") is True
    assert job_capture._is_blocked_ip("100.64.0.1") is True
    assert job_capture._is_blocked_ip("8.8.8.8") is False

    calls = []

    def fake_getaddrinfo(host, port, **kwargs):
        calls.append((host, port))
        ip = "93.184.216.34" if len(calls) == 1 else "127.0.0.1"
        return [(2, 1, 6, "", (ip, port))]

    monkeypatch.setattr(job_capture.socket, "getaddrinfo", fake_getaddrinfo)
    assert job_capture._pinned_address("rebind.test", 80) == "93.184.216.34"
    with pytest.raises(HTTPException) as error:
        job_capture._pinned_address("rebind.test", 80)
    assert error.value.status_code == 400
    assert len(calls) == 2


def test_capture_ignores_non_finite_salary():
    from app.services.job_capture import parse_job_page

    html = """
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Dev","baseSalary":
      {"currency":"USD","value":{"minValue":"NaN","unitText":"YEAR"}}}
    </script>
    """
    parsed = parse_job_page(html)
    assert parsed.fields["salary"] is None


def test_restore_rejects_cross_origin_request(client: TestClient):
    response = client.post(
        "/api/data/restore",
        headers={"Origin": "https://attacker.example", "Sec-Fetch-Site": "cross-site"},
        files={"backup": ("backup.zip", b"not a zip", "application/zip")},
    )
    assert response.status_code == 403
    assert "cross-site" in response.json()["detail"].lower()


def test_restore_rejects_backup_with_missing_attachment(client: TestClient):
    application = _create(client)
    upload = client.post(
        f"/api/applications/{application['id']}/documents",
        data={"name": "Cover letter", "document_type": "cover_letter"},
        files={"file": ("cover.txt", b"secret attachment", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    document_id = upload.json()["id"]

    backup = client.get("/api/data/backup").content
    with zipfile.ZipFile(io.BytesIO(backup)) as source:
        members = {name: source.read(name) for name in source.namelist()}
    storage_names = [name for name in members if name.startswith("storage/")]
    assert storage_names
    members.pop(storage_names[0])

    broken = io.BytesIO()
    with zipfile.ZipFile(broken, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)

    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", broken.getvalue(), "application/zip")},
    )
    assert response.status_code == 400
    assert "missing an attachment" in response.json()["detail"].lower()
    download = client.get(f"/api/documents/{document_id}/download")
    assert download.status_code == 200
    assert download.content == b"secret attachment"


def test_restore_rejects_rebinding_host_even_when_origin_matches(client: TestClient):
    backup = client.get("/api/data/backup").content
    response = client.post(
        "/api/data/restore",
        headers={
            "Host": "attacker.example",
            "Origin": "http://attacker.example",
            "Sec-Fetch-Site": "same-origin",
        },
        files={"backup": ("backup.zip", backup, "application/zip")},
    )
    assert response.status_code == 403
    assert "host" in response.json()["detail"].lower()


def test_simple_writes_reject_cross_origin_host_and_origin(client: TestClient):
    application = _create(client)
    archival = client.post(
        f"/api/applications/{application['id']}/archive",
        headers={"Host": "testserver", "Origin": "https://attacker.example"},
    )
    assert archival.status_code == 403

    upload = client.post(
        "/api/resumes/",
        headers={"Origin": "https://attacker.example"},
        data={"name": "Malicious"},
        files={"file": ("evil.txt", b"bytes", "text/plain")},
    )
    assert upload.status_code == 403
    assert client.get("/api/resumes/").json() == []


def test_restore_rejects_missing_resume_even_with_adjusted_manifest(client: TestClient):
    response = client.post(
        "/api/resumes/",
        data={"name": "Main CV"},
        files={"file": ("cv.txt", b"resume bytes", "text/plain")},
    )
    assert response.status_code == 201, response.text
    backup = client.get("/api/data/backup").content

    with zipfile.ZipFile(io.BytesIO(backup)) as source:
        members = {name: source.read(name) for name in source.namelist()}
    manifest = json.loads(members["manifest.json"])
    removed = [entry for entry in manifest["files"] if entry["path"].startswith("storage/resumes/")]
    assert removed
    for entry in removed:
        members.pop(entry["path"], None)
        manifest["files"].remove(entry)
    manifest["storage_files"] = len(manifest["files"])
    members["manifest.json"] = json.dumps(manifest).encode("utf-8")

    broken = io.BytesIO()
    with zipfile.ZipFile(broken, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    restore = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", broken.getvalue(), "application/zip")},
    )
    assert restore.status_code == 400
    assert "resume" in restore.json()["detail"].lower()
    assert [row["name"] for row in client.get("/api/resumes/").json()] == ["Main CV"]


def test_restore_rejects_reserved_storage_paths(client: TestClient):
    _create(client)
    backup = client.get("/api/data/backup").content
    with zipfile.ZipFile(io.BytesIO(backup)) as source:
        members = {name: source.read(name) for name in source.namelist()}
    manifest = json.loads(members["manifest.json"])
    manifest["storage_files"] += 1
    manifest["files"].append(
        {"path": "storage/.restore-backups/hidden", "size": 1, "sha256": "a" * 64}
    )
    members["storage/.restore-backups/hidden"] = b"x"
    members["manifest.json"] = json.dumps(manifest).encode("utf-8")
    malicious = io.BytesIO()
    with zipfile.ZipFile(malicious, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)

    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", malicious.getvalue(), "application/zip")},
    )
    assert response.status_code == 400
    assert "reserved" in response.json()["detail"].lower()


def test_empty_stage_is_a_400_not_a_500(client: TestClient):
    created = client.post(
        "/api/applications/",
        json={
            "platform_id": 1,
            "job_title": "Dev",
            "current_stage": "",
            "status": "active",
            "applied_at": "2026-01-05",
        },
    )
    assert created.status_code == 400
    application = _create(client)
    history = client.post(
        f"/api/applications/{application['id']}/history",
        json={"stage": "", "date": "2026-01-06T10:00:00"},
    )
    assert history.status_code == 400
    listing = client.get("/api/applications/", params={"stage": ""})
    assert listing.status_code == 400


def test_restore_rejects_tampered_attachment_hash(client: TestClient):
    application = _create(client)
    upload = client.post(
        f"/api/applications/{application['id']}/documents",
        data={"name": "Portfolio", "document_type": "portfolio"},
        files={"file": ("portfolio.txt", b"original attachment", "text/plain")},
    )
    document_id = upload.json()["id"]
    backup = client.get("/api/data/backup").content

    with zipfile.ZipFile(io.BytesIO(backup)) as source:
        members = {name: source.read(name) for name in source.namelist()}
    storage_names = [name for name in members if name.startswith("storage/")]
    assert storage_names
    members[storage_names[0]] = b"tampered attachment"

    tampered = io.BytesIO()
    with zipfile.ZipFile(tampered, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)

    response = client.post(
        "/api/data/restore",
        files={"backup": ("backup.zip", tampered.getvalue(), "application/zip")},
    )
    assert response.status_code == 400
    assert "integrity" in response.json()["detail"].lower()
    download = client.get(f"/api/documents/{document_id}/download")
    assert download.content == b"original attachment"


def test_backup_hashes_resume_files_too(client: TestClient):
    upload = client.post(
        "/api/resumes/",
        data={"name": "Main CV"},
        files={"file": ("cv.txt", b"resume bytes", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    backup = client.get("/api/data/backup").content
    with zipfile.ZipFile(io.BytesIO(backup)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    resume_entries = [entry for entry in manifest["files"] if entry["path"].startswith("storage/resumes/")]
    assert resume_entries
    assert len(resume_entries[0]["sha256"]) == 64
    assert resume_entries[0]["size"] == len(b"resume bytes")


def test_legacy_backup_without_hashes_still_restores(client: TestClient):
    application = _create(client)
    upload = client.post(
        f"/api/applications/{application['id']}/documents",
        data={"name": "Legacy", "document_type": "other"},
        files={"file": ("legacy.txt", b"legacy bytes", "text/plain")},
    )
    document_id = upload.json()["id"]
    backup = client.get("/api/data/backup").content

    with zipfile.ZipFile(io.BytesIO(backup)) as source:
        members = {name: source.read(name) for name in source.namelist()}
    manifest = json.loads(members["manifest.json"])
    manifest.pop("files", None)
    members["manifest.json"] = json.dumps(manifest).encode("utf-8")
    legacy = io.BytesIO()
    with zipfile.ZipFile(legacy, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)

    response = client.post(
        "/api/data/restore",
        files={"backup": ("legacy.zip", legacy.getvalue(), "application/zip")},
    )
    assert response.status_code == 200, response.text
    assert client.get(f"/api/documents/{document_id}/download").content == b"legacy bytes"


def test_safety_backup_pruning_covers_pre_restore_files(tmp_path: Path):
    from app.services.data_transfer import _prune_safety_backups

    for index in range(7):
        name = f"pre-restore-2026-01-0{index + 1}.zip" if index % 2 else f"jobappliestracker-backup-2026-01-0{index + 1}.zip"
        path = tmp_path / name
        path.write_bytes(b"x")
        os.utime(path, (index, index))

    _prune_safety_backups(tmp_path)
    remaining = sorted(path.name for path in tmp_path.glob("*.zip"))
    assert len(remaining) == 5
    assert "jobappliestracker-backup-2026-01-07.zip" in remaining


def test_cli_export_neutralizes_formulas(sqlite_db: Path, tmp_path: Path):
    _run_cli(
        sqlite_db,
        tmp_path,
        "add",
        "--role",
        "=cmd|calc",
        "--company",
        '=HYPERLINK("https://evil.test")',
    )
    destination = tmp_path / "export.csv"
    _run_cli(sqlite_db, tmp_path, "export", "--out", str(destination))
    rows = list(csv.DictReader(destination.open(encoding="utf-8")))
    assert rows[0]["company"].startswith("'=")
    assert rows[0]["job_title"].startswith("'=")


def test_cli_document_download_cannot_escape_with_document_name(sqlite_db: Path, tmp_path: Path):
    _run_cli(sqlite_db, tmp_path, "add", "--role", "Analyst", "--company", "Acme")
    source = tmp_path / "payload.txt"
    source.write_text("content", encoding="utf-8")
    added = _run_cli(
        sqlite_db,
        tmp_path,
        "document-add",
        "1",
        "--file",
        str(source),
        "--name",
        "../../pwned.txt",
        "--json",
    )
    document_id = json.loads(added.stdout)["id"]
    edited = _run_cli(
        sqlite_db,
        tmp_path,
        "document-edit",
        str(document_id),
        "--name",
        "Renamed CV",
        "--json",
    )
    assert json.loads(edited.stdout)["name"] == "Renamed CV"

    # Simulate metadata arriving from an API/MCP/backup caller: the display
    # name and stored file name can both be hostile.
    with sqlite3.connect(sqlite_db) as connection:
        connection.execute(
            "UPDATE application_document SET name = ?, file_name = ? WHERE id = ?",
            ("../../pwned.txt", "../../pwned.txt", document_id),
        )
        connection.commit()

    work = tmp_path / "work"
    work.mkdir()
    _run_cli(sqlite_db, work, "document-download", str(document_id))
    assert (work / "pwned.txt").read_text(encoding="utf-8") == "content"
    assert not (tmp_path / "pwned.txt").exists()


def test_cli_full_backup_and_restore_preserves_attachments_and_actions(
    sqlite_db: Path, tmp_path: Path
):
    _run_cli(sqlite_db, tmp_path, "add", "--role", "Backend Developer", "--company", "Acme")
    source = tmp_path / "cover.pdf"
    source.write_bytes(b"cover-attachment")
    _run_cli(
        sqlite_db,
        tmp_path,
        "document-add",
        "1",
        "--file",
        str(source),
        "--type",
        "cover_letter",
        "--name",
        "Cover letter",
    )
    _run_cli(
        sqlite_db,
        tmp_path,
        "action-add",
        "--application-id",
        "1",
        "--title",
        "Send follow-up",
        "--due",
        "2026-12-20",
    )

    archive = tmp_path / "full.zip"
    backup = _run_cli(sqlite_db, tmp_path, "backup", "--out", str(archive), "--json")
    payload = json.loads(backup.stdout)
    assert payload["storage_files"] == 1
    with zipfile.ZipFile(archive) as source_zip:
        manifest = json.loads(source_zip.read("manifest.json"))
        assert manifest["files"]
        entry = manifest["files"][0]
        assert entry["path"].startswith("storage/applications/1/")
        assert len(entry["sha256"]) == 64
        assert entry["size"] > 0

    _run_cli(sqlite_db, tmp_path, "rm", "1", "--yes")
    restored = _run_cli(
        sqlite_db,
        tmp_path,
        "restore-backup",
        "--in",
        str(archive),
        "--yes",
        "--json",
    )
    assert json.loads(restored.stdout)["restored"] is True

    work = tmp_path / "downloads"
    work.mkdir()
    _run_cli(sqlite_db, work, "document-download", "1")
    assert (work / "cover.pdf").read_bytes() == b"cover-attachment"
    actions = json.loads(_run_cli(sqlite_db, tmp_path, "actions", "--json").stdout)
    assert [row["title"] for row in actions] == ["Send follow-up"]


def test_mcp_backup_restore_export_and_document_download(sqlite_db: Path, tmp_path: Path):
    import asyncio

    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={
            **os.environ,
            "DATABASE_URL": f"sqlite:///{sqlite_db}",
            "STORAGE_DIR": str(tmp_path / "storage"),
        },
        cwd=str(BACKEND_DIR),
    )

    def payload(result):
        assert result.is_error is False, result.content
        return json.loads(result.content[0].text)

    async def scenario():
        async with Client(params) as client:
            application = payload(
                await client.call_tool(
                    "create_application", {"role": "Backend Developer", "company": "Acme"}
                )
            )
            document = payload(
                await client.call_tool(
                    "create_application_document",
                    {
                        "application_id": application["id"],
                        "name": "Portfolio",
                        "document_type": "portfolio",
                        "content_base64": base64.b64encode(b"mcp-attachment").decode("ascii"),
                    },
                )
            )
            payload(
                await client.call_tool(
                    "create_action",
                    {"application_id": application["id"], "title": "MCP reminder"},
                )
            )
            saved = payload(
                await client.call_tool(
                    "create_application",
                    {
                        "role": "Saved role",
                        "company": "Acme",
                        "status": "saved",
                        "applied_on": "2026-01-01",
                    },
                )
            )
            updated = payload(
                await client.call_tool(
                    "update_application",
                    {
                        "application_id": saved["id"],
                        "status": "active",
                        "applied_on": "2026-02-01",
                    },
                )
            )
            assert updated["applied_at"].startswith("2026-02-01")
            history = payload(
                await client.call_tool("get_application", {"application_id": saved["id"]})
            )["history"]
            assert history[0]["date"].startswith("2026-02-01")

            backup = payload(await client.call_tool("create_backup", {}))
            assert backup["counts"]["actions"] == 1
            assert backup["storage_files"] == 1
            assert "files" not in backup["manifest"]

            payload(
                await client.call_tool(
                    "delete_application",
                    {"application_id": application["id"], "confirm": True},
                )
            )
            restored = payload(
                await client.call_tool(
                    "restore_backup",
                    {"content_base64": backup["content_base64"], "confirm": True},
                )
            )
            assert restored["restored"] is True
            assert restored["counts"]["documents"] == 1

            documents = await client.call_tool(
                "list_application_documents", {"application_id": application["id"]}
            )
            assert documents.is_error is False, documents.content
            assert len(documents.structured_content["result"]) == 1

            downloaded = payload(
                await client.call_tool(
                    "download_application_document",
                    {"document_id": document["id"], "max_bytes": 1024},
                )
            )
            assert base64.b64decode(downloaded["content_base64"]) == b"mcp-attachment"
            assert "file_path" not in downloaded

            too_large = await client.call_tool(
                "download_application_document",
                {"document_id": document["id"], "max_bytes": 1},
            )
            assert too_large.is_error is True

            csv_text = await client.call_tool("export_applications_csv", {})
            assert csv_text.is_error is False, csv_text.content
            assert "Backend Developer" in csv_text.content[0].text

    asyncio.run(scenario())


def test_mark_as_applied_moves_first_history_entry(client: TestClient):
    application = _create(
        client,
        status="saved",
        applied_at="2026-01-01",
        current_stage="application",
    )
    patched = client.patch(
        f"/api/applications/{application['id']}",
        json={"status": "active", "applied_at": "2026-02-01"},
    )
    assert patched.status_code == 200, patched.text
    history = client.get(f"/api/applications/{application['id']}/history").json()
    assert history[0]["date"].startswith("2026-02-01")

    client.post(
        f"/api/applications/{application['id']}/history",
        json={"stage": "screening", "date": "2026-02-02T00:00:00"},
    )
    summary = client.get("/api/dashboard/summary").json()
    assert summary["avg_days_to_response"] == 1.0


def test_patch_with_null_clears_optional_fields(client: TestClient):
    application = _create(
        client,
        seniority="senior",
        contract_type="CLT",
        application_url="https://acme.test/job",
        job_description="old description",
    )
    cleared = client.patch(
        f"/api/applications/{application['id']}",
        json={
            "seniority": None,
            "contract_type": None,
            "application_url": None,
            "job_description": None,
        },
    )
    assert cleared.status_code == 200, cleared.text
    payload = cleared.json()
    assert payload["seniority"] is None
    assert payload["contract_type"] is None
    assert payload["application_url"] is None
    assert payload["job_description"] is None


def test_status_only_saved_to_active_uses_today_for_history(client: TestClient):
    application = _create(
        client,
        status="saved",
        applied_at="2026-01-01",
        current_stage="application",
    )
    patched = client.patch(f"/api/applications/{application['id']}", json={"status": "active"})
    assert patched.status_code == 200, patched.text
    payload = patched.json()
    assert payload["applied_at"].startswith(datetime.now().strftime("%Y-%m-%d"))
    history = client.get(f"/api/applications/{application['id']}/history").json()
    assert history[0]["date"].startswith(payload["applied_at"][:10])


def test_platform_ranking_counts_offered_status(client: TestClient):
    _create(client, company="Offered", status="offered", current_stage="application")
    _create(client, company="Silent")
    rows = client.get("/api/dashboard/platform-ranking").json()
    direct = next(row for row in rows if row["name"] == "Direct")
    assert direct["conversions"] == 1
    assert direct["conversion_rate"] == 50.0


def test_null_status_and_priority_are_validation_errors(client: TestClient):
    bad_application = client.post(
        "/api/applications/",
        json={
            "platform_id": 1,
            "job_title": "Dev",
            "current_stage": "application",
            "status": None,
            "applied_at": "2026-01-05",
        },
    )
    assert bad_application.status_code == 422

    application = _create(client)
    bad_action = client.post(
        "/api/actions/",
        json={"application_id": application["id"], "title": "Call", "status": None},
    )
    assert bad_action.status_code == 422
    bad_priority = client.post(
        "/api/actions/",
        json={"application_id": application["id"], "title": "Call", "priority": None},
    )
    assert bad_priority.status_code == 422
