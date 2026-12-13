import json
from contextlib import asynccontextmanager
from io import BytesIO

import pytest
from pydantic import SecretStr
from pydantic_ai.messages import BinaryContent, UserPromptPart
from pydantic_ai.models.test import TestModel
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base, build_engine
from app.main import app
from app.models.profile_data import ProfileData
from app.models.profile_experience import ExperienceEntry, ExperienceBullet
from app.services.resume_analysis import analyze, extract
from app.services.resume_draft import profile_text, tailor, rewrite
from app.services.resume_files import export_document, read_resume, MAX_FILE

CV = """João Gonçalves
joao@example.org

Experiência
Analista · Acme · 2021 – 2025
• Responsável pela criação de relatórios internos.
• Reduzi o tempo de análise em 25% com SQL.

Competências
Power BI, Postgres, Excel, SQL"""
JOB = "Requisitos: PostgreSQL e SQL.\nDiferenciais: Python e Power BI.\nBenefícios: cartão de crédito e SAP."


def test_job_sections_handle_long_spacing_and_inline_headings():
    posting = "Requisitos: SQL;" + " " * 12000 + "Diferenciais: Python. Benefícios: SAP."
    assert {term.label: term.weight for term in extract(posting)} == {"SQL": 3, "Python": 1}


def test_aliases_weights_and_evidence():
    result = analyze(extract(JOB), CV)
    found = {m["label"]: m for m in result["terms"]}
    assert set(found) == {"PostgreSQL", "SQL", "Power BI", "Python"}
    assert found["PostgreSQL"]["weight"] == 3
    assert "Postgres" in found["PostgreSQL"]["proof"]
    assert found["Python"]["weight"] == 1
    assert not found["Python"]["proof"]
    assert result["coverage"] == 88
    assert result["scores"] == [22, 10, 25, 18]
    assert result["score"] == 75


def test_boundaries_repetition_and_negative_evidence():
    terms = extract("Requirements: Java, SQL, C++, C#, .NET, Python and React.")
    report = analyze(terms, "JavaScript, MySQL, C#, C#, .NET, ReactJS\nNo experience with Python")
    assert {m["label"] for m in report["terms"] if m["proof"]} == {"C#", ".NET", "React"}
    assert analyze(terms, "C# C# C#")["coverage"] == analyze(terms, "C#")["coverage"]
    assert not analyze(terms, "Sem experiência em React")["coverage"]


def test_no_points_for_empty_sections_dates_phone_or_duplicate_metrics():
    report = analyze(extract(JOB), "Skills\nExperience\nSummary")
    assert report["scores"] == [0, 0, 0, 0]
    assert not analyze(extract(JOB), "1999 - 2024\n+55 11 0000-0000\n5 years of experience")["impact"]
    assert analyze(extract(JOB), CV + "\nExperiência\n• Reduzi o tempo de análise em 25% com SQL.")["scores"][1] == 10


def test_draft_ranks_within_role_and_does_not_invent():
    data = tailor(CV + "\nExperiência\nOther role\n• Improved SQL by 70% with Power BI.", extract(JOB), "pt", "Analista", "Nova", "")
    draft = data["draft"]
    assert "Analista com experiência em SQL e Power BI e conhecimentos de Postgres." in draft
    assert "Python" not in draft and "Python" not in data["letter"]
    assert draft.index("Reduzi") < draft.index("Criei") < draft.index("Other role") < draft.index("Improved")
    assert "Analista na Nova" in data["letter"]
    assert draft.count("25%") == 1
    assert "Python" in tailor(CV, extract(JOB), "pt", "", "", "Usei Python no projeto.")["draft"]


@pytest.mark.parametrize("fmt", ["pdf", "docx"])
@pytest.mark.parametrize("template", ["classic", "modern"])
def test_export_round_trip(fmt, template):
    file = export_document(CV + "\n<Admin> & QA", template, fmt)
    data = read_resume(file)
    assert "João Gonçalves" in data["text"]
    assert "<Admin> & QA" in data["text"]
    assert data["text"].index("25%") < data["text"].index("Excel")
    assert not data["scanned"]


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("test-openai"))
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr("test-anthropic"))

    class ProviderError(Exception):
        def __init__(self, status):
            self.status_code = status
            super().__init__("sensitive response with test-openai")

    class RecordingTestModel(TestModel):
        def __init__(self, owner, **values):
            super().__init__(**values)
            self.owner = owner

        async def request(self, messages, model_settings, model_request_parameters):
            self.owner.requests.append((messages, model_settings, model_request_parameters))
            return await super().request(messages, model_settings, model_request_parameters)

    class Cloud:
        def __init__(self):
            self.return_value = None
            self.error = None
            self.calls = []
            self.requests = []

        @asynccontextmanager
        async def open_model(self, question):
            self.calls.append({"provider": question.provider, "model": question.model,
                               "effort": question.effort})
            if self.error:
                raise self.error
            yield RecordingTestModel(self, custom_output_args=self.return_value), {}

        def assert_not_called(self):
            assert not self.calls

        def assert_called_once(self):
            assert len(self.calls) == 1

        def clear(self):
            self.calls.clear()
            self.requests.clear()
            self.error = None

    cloud = Cloud()
    monkeypatch.setattr("app.services.resume_ai.open_model", cloud.open_model)
    cloud.ProviderError = ProviderError
    return cloud


def response(provider, data):
    return data


def _request_parts(cloud):
    messages, _, params = cloud.requests[-1]
    parts = [part for message in messages for part in message.parts]
    system = "\n".join(part.content for part in params.instruction_parts or [])
    user = next(part.content for part in parts if isinstance(part, UserPromptPart))
    return system, user, params


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_ocr_reads_image_only_after_explicit_selection(cloud, provider):
    from app.services.resume_files import _fonts
    image = Image.new("RGB", (1000, 170), "white")
    ImageDraw.Draw(image).text((40, 35), "Python Developer 2024", font=ImageFont.truetype(str(_fonts / "Vera.ttf"), 52), fill="black")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    result = read_resume(buffer.getvalue())
    assert result["scanPages"] == 1
    cloud.assert_not_called()
    cloud.return_value = response(provider, {"page_1": "Python Developer 2024"})
    result = read_resume(buffer.getvalue(), provider)
    _, content, _ = _request_parts(cloud)
    assert isinstance(content, list) and any(isinstance(part, BinaryContent) for part in content)
    assert result["scanned"] and "Python" in result["text"]
    cloud.assert_called_once()
    read_resume(export_document(CV, "modern", "pdf"), provider)
    cloud.assert_called_once()


def test_bad_files_fail_without_saving():
    with pytest.raises(HTTPException) as invalid:
        read_resume(b"not a document")
    assert invalid.value.status_code == 422
    with pytest.raises(HTTPException) as too_large:
        read_resume(b"x" * (MAX_FILE+1))
    assert too_large.value.status_code == 413


def test_profile_omits_private_fields(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'profile.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([ProfileData(label="Full Name", value="Ana", type="text"),
                    ProfileData(label="Private", value="sensitive", type="text"),
                    ExperienceEntry(job_title="Dev", company="Acme", compensation_amount=123456,
                                    bullets=[ExperienceBullet(content="Implemented SQL reports")])])
        db.flush()
        text = profile_text(db, "pt")
        assert "Ana" in text and "Implemented SQL" in text
        assert "sensitive" not in text and "123456" not in text
    engine.dispose()


def model_response(draft):
    review = {
        "draft": draft,
        "assessment": "O resultado de SQL está ligado ao prazo de análise.",
        "question": "Quanto tempo a equipe gastava na conciliação?",
        "alternative": "Se evitou retrabalho no fechamento, descreva a etapa eliminada.",
    }
    return review


def test_rejects_new_claims(cloud):
    for claim in ("I used Python", "Saved 93% of time", "I used WidgetFlow"):
        cloud.return_value = response("openai", model_response(CV + "\n" + claim))
        with pytest.raises(HTTPException, match="introduced new skills or figures"):
            rewrite(CV, JOB, "pt", extract(JOB + "\nRequirements: WidgetFlow"), "openai")


def test_prioritize_experience_over_skill_mentions():
    report = analyze(extract(JOB), "Resumo\nSQL e Excel\n" + CV)
    terms = {m["label"]: m for m in report["terms"]}
    assert terms["SQL"]["applied"] and "25%" in terms["SQL"]["proof"]
    assert terms["PostgreSQL"]["proof"] and not terms["PostgreSQL"]["applied"]
    assert not terms["Python"]["applied"]
    assert report["coverage"] == 88


def test_local_editing_preserves_shared_credit_and_scope():
    cv = "Ana\nExperiência\n• Ajudei na implementação de alertas.\n• Responsável por automatizar a conciliação em SQL."
    draft = tailor(cv, extract(JOB), "pt", "", "", "")["draft"]
    assert draft.index("Automatizei a conciliação em SQL.") < draft.index("Contribuí para implementar alertas.")
    assert "Liderei" not in draft


@pytest.mark.parametrize(("lang", "expected"), [("pt", "Brazilian Portuguese"), ("en", "idiomatic English")])
@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_review_keeps_notes_out_of_export(cloud, lang, expected, provider):
    cloud.return_value = response(provider, model_response(CV))
    result = TestClient(app).post("/api/studio/rewrite", json={
        "cv": CV, "job": JOB, "company": "Nova", "role": "Analista", "lang": lang, "provider": provider,
    })
    assert result.status_code == 200
    cloud.assert_called_once()
    call = cloud.calls[-1]
    system, prompt, params = _request_parts(cloud)
    model = settings.OPENAI_MODEL if provider == "openai" else settings.ANTHROPIC_MODEL
    assert call == {"provider": provider, "model": model, "effort": None}
    assert expected in system and "root cause" in system and "hypothesis" in system
    assert set(params.output_tools[0].parameters_json_schema["required"]) == {
        "draft", "assessment", "question", "alternative"}
    prompt_text = "".join(part for part in prompt if isinstance(part, str)) if isinstance(prompt, list) else prompt
    brief = json.loads(prompt_text)
    assert brief["role"] == "Analista" and brief["company"] == "Nova"
    assert brief["priority"] == ["PostgreSQL", "SQL"]
    assert brief["resume"] == CV
    review = result.json()
    assert review["question"] and review["assessment"] and review["alternative"]
    pdf = export_document(review["draft"], "modern", "pdf")
    exported = read_resume(pdf)["text"]
    assert "25%" in exported and "retrabalho" not in exported and "conciliação" not in exported


def test_rejects_unstructured_comments(cloud):
    cloud.return_value = {"unstructured": CV + "\nMy comments"}
    with pytest.raises(HTTPException, match="incomplete response"):
        rewrite(CV, JOB, "pt", extract(JOB), "openai")


@pytest.mark.parametrize(("provider", "model", "effort"), [
    ("openai", "gpt-5.4", "xhigh"),
    ("anthropic", "claude-opus-4-6", "max"),
])
def test_api_model_and_effort_are_validated_and_forwarded(cloud, provider, model, effort):
    client = TestClient(app)
    options = client.post("/api/studio/models/" + provider).json()["models"]
    assert any(m["id"] == model and effort in m["efforts"] for m in options)
    payload = {"cv": CV, "job": JOB, "provider": provider, "model": model, "effort": effort}
    assert client.post("/api/studio/rewrite", json={**payload, "effort": "invalid"}).status_code == 422
    assert client.post("/api/studio/rewrite", json={**payload, "model": "invalid"}).status_code == 422
    cloud.assert_not_called()
    cloud.return_value = response(provider, model_response(CV))
    assert client.post("/api/studio/rewrite", json=payload).status_code == 200
    assert cloud.calls[-1] == {"provider": provider, "model": model, "effort": effort}


def test_only_configured_providers_are_offered_and_secrets_are_private(cloud, monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(settings, "CODEX_ENABLED", False)
    payload = {"cv": CV, "job": JOB}
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr(""))
    result = client.post("/api/studio/review", json=payload)
    assert result.json()["providers"] == [{"id": "openai", "model": settings.OPENAI_MODEL}]
    assert "test-openai" not in result.text
    for fields in [{}, {"provider": "anthropic"}, {"provider": "unknown"}]:
        assert client.post("/api/studio/rewrite", json={**payload, **fields}).status_code == 422
    cloud.assert_not_called()


@pytest.mark.parametrize("status", [302, 401, 429, 500])
def test_provider_error_is_redacted_without_retry_or_fallback(cloud, status):
    cloud.error = cloud.ProviderError(status)
    with pytest.raises(HTTPException) as error:
        rewrite(CV, JOB, "pt", extract(JOB), "openai")
    assert "sensitive" not in error.value.detail and "test-openai" not in error.value.detail
    cloud.assert_called_once()


def test_review_and_rescore_api():
    client = TestClient(app)
    payload = {"cv": CV, "job": JOB}
    result = client.post("/api/studio/review", json=payload).json()
    assert result["lang"] == "pt"
    payload["terms"] = [{"label": "SQL", "weight": 3}]
    assert client.post("/api/studio/review", json=payload).json()["coverage"] == 100
    payload["cv"] = "   "
    assert client.post("/api/studio/review", json=payload).status_code == 422
