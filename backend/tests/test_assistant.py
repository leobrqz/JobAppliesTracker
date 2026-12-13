import json
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.application import Application
from app.models.profile_about_me import ProfileAboutMe
from app.models.profile_data import ProfileData
from app.models.profile_skill import SkillItem


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    engine = build_engine(f"sqlite:///{tmp_path}/workspace.db")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)
    def local():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = local
    try:
        yield TestClient(app, base_url="http://localhost"), sessions
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def reply(action="answer", **values):
    return dict(answer="Review this", action=action, arguments=json.dumps(values))


def ask(c, provider="codex", **extra):
    return c.post("/api/assistant/ask", json={"question": "My next role", "provider": provider, **extra})


@pytest.mark.parametrize(("provider", "model"), [("openai", "gpt-5.4"), ("anthropic", "claude-sonnet-4-6")])
def test_direct_provider_chat_contract(client, monkeypatch, provider, model):
    c, _ = client
    monkeypatch.setattr(settings, provider.upper() + "_API_KEY", SecretStr("example-key"))
    monkeypatch.setattr(settings, provider.upper() + "_MODEL", model)
    text = json.dumps(reply("remember", text="Automated reconciliation.", scope="resume"))
    if provider == "openai":
        envelope = {"status": "completed", "output": [
            {"type": "message", "content": [{"type": "output_text", "text": text}]}]}
    else:
        envelope = {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}
    with patch("app.services.resume_ai.httpx.post", return_value=httpx.Response(200, json=envelope)) as request:
        result = ask(c, provider, model=model, effort="high")
    request.assert_called_once()
    payload = request.call_args.kwargs["json"]
    assert payload["model"] == model
    assert (payload.get("reasoning") or payload["output_config"])["effort"] == "high"
    schema = (payload.get("text") or payload["output_config"])["format"]["schema"]
    assert schema["required"] == ["answer", "action", "arguments"]
    assert result.json()["state"] == "pending"
    assert c.get("/api/assistant/notes").json() == []
    assert c.post(f"/api/assistant/turns/{result.json()['id']}/apply").status_code == 200
    assert c.get("/api/assistant/notes").json()[0]["scope"] == "resume"


@pytest.mark.parametrize("provider", ["openai", "anthropic", "codex"])
def test_job_search_and_approval(client, provider):
    c, sessions = client
    with patch("app.services.resume_ai.generate", return_value=reply("save_job", role="Engineer", company="Acme")) as model:
        turn = ask(c, provider, model="some-model", effort="high").json()
        assert model.call_args.kwargs == {"model": "some-model", "effort": "high"}
        assert model.call_args.args[0] == provider
    assert turn["state"] == "pending"
    with sessions() as db:
        assert not db.query(Application).count()
    action = f"/api/assistant/turns/{turn['id']}/apply"
    assert c.post(action).json()["state"] == "applied"
    assert c.post(action).status_code == 409
    with sessions() as db:
        row = db.query(Application).one()
        assert row.company == "Acme" and row.status == "saved" and len(row.history) == 1
        db.add(ProfileData(label="Email", type="email", value="hidden@example.org"))
        db.commit()
    with patch("app.services.resume_ai.generate", side_effect=[reply("search", query="Acme"), reply()]) as model:
        assert ask(c, provider, thread=turn["thread"]).status_code == 200
        payload = json.loads(model.call_args.args[2])
        assert payload["search_result"]["total"] == 1 and payload["history"][0]["state"] == "applied"
        assert "hidden@" not in model.call_args.args[2]
    url = "/api/assistant/threads/" + turn["thread"]
    assert c.get("/api/assistant/threads").json()["threads"][0]["id"] == turn["thread"]
    assert len(c.get(url).json()) == 2
    assert c.delete(url).json()["deleted"] == 2
    assert not c.get(url).json()


def test_invalid_actions_dismissal_and_profile(client):
    c, sessions = client
    with patch("app.services.resume_ai.generate") as model:
        for invalid in [reply("shell"), reply("save_job", role="Developer", company="Acme", url="javascript:bad"),
                        reply("profile", field="Salary", value="high"), reply("remember", text="x", scope="private")]:
            model.return_value = invalid
            assert ask(c).status_code == 502
        model.return_value = reply("profile", field="About me", value="Designer")
        one, two = ask(c).json(), ask(c).json()
        assert c.post(f"/api/assistant/turns/{one['id']}/apply").status_code == 200
        assert c.post(f"/api/assistant/turns/{two['id']}/apply").status_code == 409
        assert c.post(f"/api/assistant/turns/{two['id']}/dismiss").status_code == 200
        model.return_value = reply("skill", group="Languages", name="Rust")
        skill = ask(c).json()
        assert c.post(f"/api/assistant/turns/{skill['id']}/apply").status_code == 200
    with sessions() as db:
        assert db.get(ProfileAboutMe, 1).description == "Designer"
        assert db.query(SkillItem).one().name == "Rust"


def test_memory_scope_revision_and_grounding(client):
    c, _ = client
    url = "/api/assistant/notes"
    note = {"text": "Automated 42 reports with Python.", "scope": "resume"}
    saved = c.post(url, json=note).json()
    assert saved["version"] == 1
    ref = {"id": saved["id"], "version": 1}
    assert c.post("/api/assistant/import", json={"notes": [note, note]}).json()["added"] == 0
    private = c.post(url, json={"text":"private fact", "scope":"private"}).json()
    c.post(url, json={"text":"chat fact", "scope":"chat"})
    with patch("app.services.resume_ai.generate", return_value=reply("revise", id=saved["id"], text="Corrected")) as model:
        turn = ask(c).json()
        assert "private fact" not in model.call_args.args[2] and "chat fact" in model.call_args.args[2]
        assert turn["proposal"]["values"]["scope"] == "resume"
    posting = {"cv":"Built dashboards in SQL.", "job":"Requirements: Python, SQL.", "provider":"codex", "suggest":True}
    assert [n["id"] for n in c.post("/api/studio/context", json=posting).json()] == [saved["id"]]
    with patch("app.services.resume_draft.generate") as model:
        assert c.post("/api/studio/rewrite", json={**posting, "notes":[private]}).status_code == 409
        model.assert_not_called()
        model.side_effect = lambda *a, **k: dict(draft=note["text"], memory=posting["cv"],
                                                  assessment="Done", question="", alternative="")
        assert c.post("/api/studio/rewrite", json=posting).status_code == 422
        result = c.post("/api/studio/rewrite", json={**posting, "notes":[ref]})
        assert result.json()["memory"] == posting["cv"]
        assert "chat fact" not in model.call_args.args[2] and "private fact" not in model.call_args.args[2]
        target = f"{url}/{saved['id']}?version=1"
        assert c.put(target, json={**note, "scope":"private"}).json()["version"] == 2
        assert c.delete(target).status_code == 409
        assert c.post("/api/studio/rewrite", json={**posting, "notes":[ref]}).status_code == 409
        assert c.post(f"/api/assistant/turns/{turn['id']}/apply").status_code == 409


def test_cli_memory(cli):
    assert cli("memory", "add", "--text", "hello", "--scope", "private").returncode == 0
    result = json.loads(cli("memory", "list", "--json").stdout)
    assert result[0]["scope"] == "private"
    assert cli("memory", "edit", "1", "--version", "1", "--text", "new").returncode == 0
    assert cli("memory", "delete", "1", "--version", "1").returncode != 0
    assert cli("memory", "delete", "1", "--version", "2").returncode == 0


CV = "Ana Example\nExperience\nAutomated 42 reports with SQL."


def save_job(c):
    with patch("app.services.resume_ai.generate", return_value=reply("save_job", role="QA", company="Acme")):
        turn = ask(c).json()
    assert c.post(f"/api/assistant/turns/{turn['id']}/apply").status_code == 200


def test_studio_versions_and_guarded_link(client):
    c, sessions = client
    save_job(c)
    payload = dict(name="Ana", cv=CV, job_id=1)
    result = c.post("/api/studio/save", json=payload)
    assert result.status_code == 201, result.text
    first = result.json()["id"]
    assert c.post("/api/studio/save", json=payload).status_code == 409
    second = c.post("/api/studio/save", json={**payload, "previous_id": first, "cv": CV + " Added detail."}).json()
    assert second["name"] == "Ana (2).pdf"
    assert len(c.get("/api/resumes/").json()) == 2
    assert "Added detail." not in c.get(f"/api/studio/import/{first}").json()["text"]
    with sessions() as db:
        job = db.get(Application, 1)
        assert job.resume_id == second["id"] and job.status == "saved"
    with patch("app.services.resume_draft.generate", return_value=dict(
            draft=CV, question="", assessment="Revised", alternative="")) as model:
        assert c.post("/api/studio/rewrite", json=dict(cv=CV, job="Required: SQL", provider="codex",
                                                     instructions="Keep it short")).status_code == 200
        assert json.loads(model.call_args.args[2])["edit_request"] == "Keep it short"


def test_chat_resume_sharing_revisions_and_archives(client):
    c, _ = client
    for label, content in [("First", CV), ("Second", "Different private document.")]:
        assert c.post("/api/studio/save", json={"name":label,"cv":content,"format":"docx"}).status_code == 201
    with patch("app.services.resume_ai.generate", return_value=reply()) as model:
        ask(c)
        assert "42 reports" not in model.call_args.args[2]
        assert "First.docx" in model.call_args.args[2]
        model.return_value = reply("draft_resume", name="Rewrite", cv=CV)
        first = ask(c, resume_ids=[1]).json()
        context = json.loads(model.call_args.args[2])
        assert "42 reports" in context["attached_resumes"][0]["text"]
        assert "Different private" not in model.call_args.args[2]
        assert first["state"] == "pending"
        assert ask(c, draft_id=first["id"]).status_code == 409
        next_turn = ask(c, thread=first["thread"], draft_id=first["id"]).json()
        assert json.loads(model.call_args.args[2])["current_draft"] == CV
        url = f"/api/assistant/turns/{next_turn['id']}/apply"
        assert c.post(url).json()["proposal"]["saved"]["name"] == "Rewrite.pdf"
        assert c.post(url).status_code == 409
        assert len(c.get("/api/resumes/").json()) == 3
        model.return_value = reply("draft_resume", name="Bad", cv=CV + " Increased sales 67%.")
        assert ask(c, resume_ids=[1]).status_code == 422
        c.post("/api/resumes/2/archive")
        model.reset_mock()
        assert ask(c, resume_ids=[2]).status_code == 404
        assert ask(c, resume_ids=[1,2,3]).status_code == 422
        model.assert_not_called()


def test_application_metrics_and_link_confirmation(client):
    c, sessions = client
    save_job(c)
    c.post("/api/studio/save", json={"name":"Data","cv":CV})
    link = reply("link_resume", job_id=1, resume_id=1, applied_on="2025-04-08")
    with patch("app.services.resume_ai.generate", return_value=link) as model:
        turn = ask(c).json()
        assert turn["proposal"]["link"]["resume"] == "Data.pdf"
        stale = ask(c).json()
        dashboard = json.loads(model.call_args.args[2])["dashboard"]
        assert dashboard["total_saved"] == 1 and dashboard["total_applications"] == 0
        assert c.post(f"/api/assistant/turns/{turn['id']}/apply").status_code == 200
        assert c.post(f"/api/assistant/turns/{stale['id']}/apply").status_code == 409
    with sessions() as db:
        job = db.get(Application, 1)
        assert job.status == "active" and job.resume_id == 1
        assert job.applied_at.date().isoformat() == "2025-04-08" and job.history[0].date == job.applied_at
    for start, count in [("2025-04-01", 1), ("2025-04-11", 0)]:
        with patch("app.services.resume_ai.generate", side_effect=[
                reply("metrics", start=start, end="2025-04-30", resume_id=1), reply()]) as model:
            assert ask(c).status_code == 200
            context = json.loads(model.call_args.args[2])
            assert context["jobs"]["items"][0]["resume_id"] == 1
            assert context["dashboard"]["total_applications"] == 1
            assert context["metrics_result"]["total_applications"] == count
