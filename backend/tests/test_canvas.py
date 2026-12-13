import json
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models.test import TestModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base, build_engine, get_db
from app.main import app


@pytest.fixture
def canvas_client(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'canvas.db'}")
    Base.metadata.create_all(engine)

    def local_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = local_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def document_payload(document_id=None):
    return {
        "document_id": document_id or str(uuid4()),
        "name": "Backend engineer",
        "sections": [
            {
                "id": str(uuid4()),
                "title": "Experience",
                "text": "Experience\nAcme · 2021–2025\n• Reduced processing time by 25% with SQL.",
                "origins": [0, 0, 1],
            }
        ],
        "sources": ["Profile", "Candidate edit"],
        "template": "modern",
        "letter": "Dear hiring team,\nI am applying for this role.",
        "job_id": None,
        "original": {
            "cv": "Ana Silva\nExperience\nReduced processing time by 25% with SQL.",
            "job": "Requirements: SQL and Python.",
            "role": "Backend Engineer",
            "company": "Acme",
            "lang": "en",
        },
    }


def test_canvas_versions_save_read_filter_and_restore(canvas_client):
    payload = document_payload()
    saved = canvas_client.post("/api/studio/canvas/versions", json=payload)
    assert saved.status_code == 201
    summary = saved.json()
    assert summary["document_id"] == payload["document_id"]
    assert summary["name"] == "Backend engineer"

    history = canvas_client.get("/api/studio/canvas/versions", params={"document_id": payload["document_id"]})
    assert history.status_code == 200
    assert [version["id"] for version in history.json()] == [summary["id"]]

    restored = canvas_client.get(f"/api/studio/canvas/versions/{summary['id']}")
    assert restored.status_code == 200
    assert restored.json()["sections"] == payload["sections"]
    assert restored.json()["original"]["cv"] == payload["original"]["cv"]
    assert restored.json()["original"]["role"] == payload["original"]["role"]
    assert restored.json()["letter"] == payload["letter"]

    second = {**payload, "name": "Backend engineer · reviewed"}
    canvas_client.post("/api/studio/canvas/versions", json=second)
    all_versions = canvas_client.get("/api/studio/canvas/versions").json()
    assert len(all_versions) == 2
    assert all_versions[0]["name"] == "Backend engineer · reviewed"


def test_canvas_rejects_invalid_line_provenance(canvas_client):
    payload = document_payload()
    payload["sections"][0]["origins"] = [1]
    result = canvas_client.post("/api/studio/canvas/versions", json=payload)
    assert result.status_code == 422


def test_canvas_open_supports_documents_without_job_requirements(canvas_client):
    opened = canvas_client.post("/api/studio/canvas/open", json={"cv": "Ana Silva\nExperience\nBuilt APIs"})
    assert opened.status_code == 200
    assert opened.json()["terms"] == []
    assert "providers" in opened.json()


def test_canvas_layout_reports_real_pdf_page_starts(canvas_client):
    rows = ["Experience", "Acme · 2021–2025"]
    rows.extend(f"• Built service {index} and improved SQL data processing for customer teams." for index in range(100))
    result = canvas_client.post("/api/studio/canvas/layout", json={
        "cv": "\n".join(rows),
        "template": "modern",
        "format": "pdf",
    })
    assert result.status_code == 200
    pages = result.json()
    assert len(pages) >= 2
    assert pages[0].casefold() == "experience"
    assert all(isinstance(start, str) and start for start in pages)


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("canvas-test-key"))

    class RecordingTestModel(TestModel):
        def __init__(self, owner, **values):
            super().__init__(**values)
            self.owner = owner

        async def request(self, messages, model_settings, model_request_parameters):
            self.owner.requests.append((messages, model_settings, model_request_parameters))
            return await super().request(messages, model_settings, model_request_parameters)

    class Cloud:
        @asynccontextmanager
        async def open_model(self, question):
            self.calls.append((question.provider, question.model, question.effort))
            yield RecordingTestModel(self, custom_output_args=self.return_value), {}

    cloud = Cloud()
    cloud.return_value = None
    cloud.requests = []
    cloud.calls = []
    monkeypatch.setattr("app.services.resume_ai.open_model", cloud.open_model)
    return cloud


def test_excerpt_rewrite_keeps_instructions_and_limits_scope(canvas_client, cloud):
    response = {
        "draft": "• Reduced processing time by 25% using SQL.",
        "assessment": "The change makes the result easier to scan.",
        "question": "Can you confirm how much time the team saved?",
        "alternative": "Use the original phrasing if that is more accurate.",
        "memory": "",
    }
    cloud.return_value = response
    result = canvas_client.post("/api/studio/rewrite", json={
        "cv": "• Reduced processing time by 25% with SQL.",
        "job": "Requirements: SQL and Python.",
        "role": "Backend Engineer",
        "company": "Acme",
        "lang": "en",
        "provider": "openai",
        "fragment": True,
        "instructions": "Shorten this bullet while preserving the facts.",
        "suggest": True,
    })
    assert result.status_code == 200, result.text
    messages, _, parameters = cloud.requests[0]
    parts = [part for message in messages for part in message.parts]
    user = next(part.content for part in parts if isinstance(part, UserPromptPart))
    prompt = "".join(part for part in user if isinstance(part, str)) if isinstance(user, list) else user
    brief = json.loads(prompt)
    assert brief["resume"] == "• Reduced processing time by 25% with SQL."
    assert brief["edit_request"] == "Shorten this bullet while preserving the facts."
    system = "\n".join(part.content for part in parameters.instruction_parts or [])
    assert "ONLY the selected excerpt" in system
    assert cloud.calls == [("openai", settings.OPENAI_MODEL, None)]
    assert result.json()["draft"] == response["draft"]
