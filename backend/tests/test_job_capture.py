from datetime import datetime
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.models.application_document import ApplicationDocument
from app.core.config import settings
from app.core.database import Base, build_engine, get_db
from app.models.application import Application
from app.models.job_platform import JobPlatform
from app.routes.application_document import router as document_router
from app.routes.job_capture import router as capture_router
from app.services import job_capture
from app.services.job_capture import FetchedPage, fetch_job_page, normalize_job_url, parse_job_page

HTML = """
<html>
  <head>
    <meta property="og:site_name" content="Acme Jobs" />
    <title>Senior Backend Engineer | Acme Jobs</title>
  </head>
  <body>
    <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": "Senior Backend Engineer",
        "description": "<p>Build APIs with Python and SQL.</p><ul><li>Remote friendly</li></ul>",
        "hiringOrganization": {"@type": "Organization", "name": "Acme"},
        "employmentType": "FULL_TIME",
        "jobLocationType": "TELECOMMUTE",
        "jobLocation": {"address": {"addressLocality": "Sao Paulo", "addressCountry": "BR"}},
        "baseSalary": {
          "currency": "BRL",
          "value": {"minValue": 12000, "unitText": "MONTHLY"}
        }
      }
    </script>
  </body>
</html>
"""


@pytest.fixture()
def api(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    engine = build_engine(f"sqlite:///{tmp_path / 'capture.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as db:
        db.add(JobPlatform(name="Direct", registered_at=datetime(2026, 1, 1)))
        db.add(
            Application(
                platform_id=1,
                job_title="Backend Engineer",
                company="Acme",
                application_url="https://acme.test/jobs/1?utm_source=feed",
                current_stage="application",
                status="active",
                applied_at=datetime(2026, 1, 1),
            )
        )
        db.add(
            Application(
                platform_id=1,
                job_title="Designer",
                company="Globex",
                current_stage="application",
                status="saved",
                applied_at=datetime(2026, 1, 2),
            )
        )
        db.commit()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    test_app = FastAPI()
    test_app.include_router(capture_router)
    test_app.include_router(document_router)
    test_app.dependency_overrides[get_db] = override_get_db
    with TestClient(test_app) as client:
        yield client, Session
    engine.dispose()


def test_normalize_url_removes_trackers_and_fragment():
    assert (
        normalize_job_url("HTTPS://Example.COM/jobs/1?utm_source=x&id=7#apply")
        == "https://example.com/jobs/1?id=7"
    )
    with pytest.raises(HTTPException):
        normalize_job_url("file:///etc/passwd")
    with pytest.raises(HTTPException):
        normalize_job_url("https://user:pass@example.com/job")


def test_fetch_rejects_local_and_private_targets():
    for url in ("http://localhost/jobs/1", "http://127.0.0.1/jobs/1", "http://10.0.0.2/jobs/1"):
        with pytest.raises(HTTPException) as error:
            fetch_job_page(url)
        assert error.value.status_code == 400


def test_parse_job_posting_from_json_ld():
    parsed = parse_job_page(HTML)
    assert parsed.source == "json-ld"
    assert parsed.fields["job_title"] == "Senior Backend Engineer"
    assert parsed.fields["company"] == "Acme"
    assert parsed.fields["work_mode"] == "remote"
    assert parsed.fields["contract_type"] == "full-time"
    assert parsed.fields["seniority"] == "senior"
    assert str(parsed.fields["salary"]) == "12000"
    assert parsed.fields["salary_currency"] == "BRL"
    assert parsed.fields["pay_period"] == "monthly"
    assert "Remote friendly" in (parsed.description or "")


def test_preview_returns_editable_fields_and_url_duplicate(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(
        job_capture,
        "fetch_job_page",
        lambda _url: FetchedPage(url="https://acme.test/jobs/1", html=HTML),
    )
    response = client.post(
        "/api/job-capture/preview",
        json={"url": "https://acme.test/jobs/1", "company": "Acme", "job_title": "Backend Engineer"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["fields"]["job_title"] == "Senior Backend Engineer"
    assert payload["description"]
    kinds = {(item["application_id"], item["match_type"]) for item in payload["duplicates"]}
    assert (1, "url") in kinds
    assert (1, "company_role") not in kinds


def test_duplicate_endpoint_matches_company_and_role(api):
    client, _ = api
    response = client.get(
        "/api/job-capture/duplicates",
        params={"company": "acme", "job_title": "backend engineer"},
    )
    assert response.status_code == 200
    assert [(item["application_id"], item["match_type"]) for item in response.json()] == [
        (1, "company_role")
    ]


def test_documents_upload_list_download_delete(api):
    client, _ = api
    upload = client.post(
        "/api/applications/1/documents",
        files={"file": ("cv.pdf", b"%PDF-1.4 fictional", "application/pdf")},
        data={"name": "CV for Acme", "document_type": "resume"},
    )
    assert upload.status_code == 201, upload.text
    document = upload.json()
    assert document["name"] == "CV for Acme"
    assert document["size_bytes"] == len(b"%PDF-1.4 fictional")

    listed = client.get("/api/applications/1/documents")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [document["id"]]

    downloaded = client.get(f"/api/documents/{document['id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == b"%PDF-1.4 fictional"

    deleted = client.delete(f"/api/documents/{document['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/documents/{document['id']}").status_code == 404


def test_document_upload_rejects_unknown_application(api):
    client, _ = api
    response = client.post(
        "/api/applications/999/documents",
        files={"file": ("cv.pdf", b"x", "application/pdf")},
        data={"document_type": "resume"},
    )
    assert response.status_code == 404


def test_cli_capture_and_documents(cli, monkeypatch, tmp_path: Path):
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "storage"))
    html_file = tmp_path / "job.html"
    html_file.write_text(HTML, encoding="utf-8")

    captured = cli(
        "capture",
        "--url",
        "https://acme.test/jobs/9",
        "--html-file",
        str(html_file),
        "--save",
        "--json",
    )
    assert captured.returncode == 0, captured.stderr
    payload = __import__("json").loads(captured.stdout)
    assert payload["job_title"] == "Senior Backend Engineer"
    assert payload["company"] == "Acme"
    assert payload["job_description"]

    duplicate = cli(
        "capture",
        "--url",
        "https://acme.test/jobs/9",
        "--html-file",
        str(html_file),
        "--save",
        "--json",
    )
    assert duplicate.returncode == 1
    assert "duplicate" in duplicate.stdout

    forced = cli(
        "capture",
        "--url",
        "https://acme.test/jobs/9",
        "--html-file",
        str(html_file),
        "--save",
        "--force-duplicate",
        "--json",
    )
    assert forced.returncode == 0, forced.stderr

    document = tmp_path / "cover.txt"
    document.write_text("fictional cover letter", encoding="utf-8")
    attached = cli(
        "document-add",
        str(payload["id"]),
        "--file",
        str(document),
        "--type",
        "cover_letter",
        "--name",
        "Cover letter",
        "--json",
    )
    assert attached.returncode == 0, attached.stderr
    document_id = __import__("json").loads(attached.stdout)["id"]
    listed = cli("documents", str(payload["id"]), "--json")
    assert [item["id"] for item in __import__("json").loads(listed.stdout)] == [document_id]
    removed = cli("document-rm", str(document_id), "--yes", "--json")
    assert removed.returncode == 0, removed.stderr


def test_mcp_capture_and_document_tools(sqlite_db: Path, tmp_path: Path):
    import asyncio
    import base64
    import json
    import os
    import sys

    from mcp import Client, StdioServerParameters

    backend_dir = Path(__file__).resolve().parent.parent
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={
            **os.environ,
            "DATABASE_URL": f"sqlite:///{sqlite_db}",
            "STORAGE_DIR": str(tmp_path / "storage"),
        },
        cwd=str(backend_dir),
    )

    async def scenario():
        async with Client(params) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {
                "preview_job_url",
                "check_job_duplicates",
                "list_application_documents",
                "create_application_document",
                "delete_application_document",
            } <= tools

            blocked = await client.call_tool("preview_job_url", {"url": "http://127.0.0.1/jobs/1"})
            assert blocked.is_error is True

            created = await client.call_tool(
                "create_application",
                {"role": "Backend Engineer", "company": "Acme", "status": "saved"},
            )
            application_id = json.loads(created.content[0].text)["id"]
            attached = await client.call_tool(
                "create_application_document",
                {
                    "application_id": application_id,
                    "name": "Cover letter",
                    "document_type": "cover_letter",
                    "content_base64": base64.b64encode(b"fictional").decode(),
                },
            )
            assert attached.is_error is False, attached.content
            document_id = json.loads(attached.content[0].text)["id"]
            listed = await client.call_tool(
                "list_application_documents", {"application_id": application_id}
            )
            assert [item["id"] for item in listed.structured_content["result"]] == [document_id]
            removed = await client.call_tool(
                "delete_application_document", {"document_id": document_id, "confirm": True}
            )
            assert removed.is_error is False, removed.content

    asyncio.run(scenario())


def test_normalize_url_rejects_invalid_port():
    with pytest.raises(HTTPException):
        normalize_job_url("https://example.com:not-a-port/jobs/1")


def test_cleanup_warning_excludes_stored_paths(monkeypatch, caplog):
    from app.services import application_document

    def unavailable(path):
        raise OSError(path)

    monkeypatch.setattr(application_document, "delete_file", unavailable)
    application_document.delete_document_files(["private-folder/letter.pdf"])
    assert "file cleanup failed" in caplog.text
    assert "private-folder" not in caplog.text


def test_deleting_application_removes_document_files(api):
    client, Session = api
    upload = client.post(
        "/api/applications/1/documents",
        files={"file": ("notes.txt", b"fictional notes", "text/plain")},
        data={"document_type": "other"},
    )
    assert upload.status_code == 201, upload.text
    with Session() as db:
        from app.services.application import delete_application

        document = db.query(ApplicationDocument).first()
        stored = Path(settings.storage_path) / document.file_path
        assert stored.exists()
        assert delete_application(db, 1) is True
    assert not stored.exists()
