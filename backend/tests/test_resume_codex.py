import json
from io import BytesIO
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.main import app
from app.services import resume_ai, resume_codex as codex


@pytest.fixture
def studio(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr(""))
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr(""))
    monkeypatch.setattr(settings, "CODEX_MODEL", "")
    monkeypatch.setattr(settings, "CODEX_ENABLED", True)
    monkeypatch.setattr(codex, "executable", lambda: "codex.exe")
    monkeypatch.setattr(resume_ai, "open_model", lambda *_: pytest.fail("Unexpected cloud provider call"))
    return TestClient(app)


def test_rewrite_with_chatgpt_only(studio, monkeypatch):
    cv = "Ana Silva\nExperiência\n• Automatizei relatórios em SQL."
    data = {"cv": cv, "job": "Requisitos: SQL, Excel."}
    def run(system, prompt, schema, images, model, effort):
        assert json.loads(prompt)["resume"] == cv
        assert "resume editor" in system and not images
        assert set(schema["required"]) == {"assessment", "draft", "alternative", "question"}
        return json.dumps({"draft": cv, "assessment": "Exemplo de SQL.", "alternative": "", "question": ""})
    monkeypatch.setattr(codex, "run", run)
    response = studio.post("/api/studio/review", json=data)
    assert response.json()["providers"] == [{"id": "codex", "model": "ChatGPT login"}]
    result = studio.post("/api/studio/rewrite", json={**data, "provider": "codex"})
    assert result.status_code == 200
    assert result.json()["draft"] == cv


def test_no_fallback_on_malformed_output(studio, monkeypatch):
    monkeypatch.setattr(codex, "run", lambda *_: "not a JSON object")
    with pytest.raises(HTTPException, match="incomplete response"):
        resume_ai.transcribe("codex", ["image"])


def test_disable_even_when_present(monkeypatch):
    monkeypatch.setattr(settings, "CODEX_ENABLED", False)
    assert codex.executable() is None
    with pytest.raises(HTTPException, match="Install the Codex CLI"):
        codex.run("system", "data", {}, ())


def _event(method, params):
    return {"method": method, "params": params}


def _reply(i, **result):
    return {"id": i, "result": result}


def _child(monkeypatch, tmp_path, *events):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "private")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private")
    (tmp_path / "config.toml").write_text('[mcp_servers.demo]\ncommand="external"\n')
    process = MagicMock()
    process.__enter__.return_value = process
    process.poll.return_value = None
    process.stdin = BytesIO()
    process.stdout = BytesIO(b"".join(json.dumps(e).encode() + b"\n" for e in events))
    launch = MagicMock(return_value=process)
    monkeypatch.setattr(codex.subprocess, "Popen", launch)
    return process, launch


def _start(enabled=False):
    return [
        _reply(1), _reply(2, account={"type": "chatgpt"}),
        _reply(3, config={"model_provider": "openai", "web_search": "disabled",
                          "features": dict.fromkeys(["shell_tool", "apps", "hooks", "plugins", "multi_agent"], False),
                          "mcp_servers": {"demo": {"enabled": enabled}}}),
        _reply(4, thread={"id": "t"}),
        _reply(5, turn={"id": "turn"}),
    ]


def test_isolated_process_scans_without_shell_or_secrets(studio, monkeypatch, tmp_path):
    message = {"type": "agentMessage", "text": '{"page_1":"Ana Silva"}'}
    child, launch = _child(monkeypatch, tmp_path, *_start(),
        _event("item/completed", {"threadId": "t", "turnId": "turn", "item": message}),
        _event("turn/completed", {"threadId": "t", "turn": {"id": "turn", "status": "completed"}}))
    assert resume_ai.transcribe("codex", ["encoded"]) == ["Ana Silva"]
    assert launch.call_args.kwargs["shell"] is False
    assert not {"OPENAI_API_KEY", "ANTHROPIC_API_KEY"} & launch.call_args.kwargs["env"].keys()
    args = launch.call_args.args[0]
    assert "encoded" not in str(args)
    assert 'mcp_servers.demo={command="",enabled=false}' in args
    calls = {msg["method"]: msg["params"] for msg in map(json.loads, child.stdin.getvalue().splitlines())}
    assert calls["thread/start"]["ephemeral"] and calls["thread/start"]["sandbox"] == "read-only"
    assert calls["thread/start"]["environments"] == calls["turn/start"]["environments"] == []
    assert calls["turn/start"]["input"][0]["url"] == "data:image/jpeg;base64,encoded"
    child.kill.assert_called_once()


@pytest.mark.parametrize(("events", "code"), [
    ([_reply(1), _reply(2, account={"type": "apiKey"})], 401),
    (_start(enabled=True), 503),
    ([*_start(), _event("item/started", {"item": {"type": "commandExecution"}})], 502),
    ([*_start(), _event("turn/completed", {"threadId": "t", "turn": {"id": "turn", "status": "failed",
      "error": {"message": "usage limit private"}}})], 429),
])
def test_session_errors_are_redacted_and_stopped(studio, monkeypatch, tmp_path, events, code):
    child, _ = _child(monkeypatch, tmp_path, *events)
    with pytest.raises(HTTPException) as err:
        resume_ai.transcribe("codex", ["encoded"])
    assert err.value.status_code == code
    assert "private" not in err.value.detail
    child.kill.assert_called_once()


def test_catalog_and_turn_use_current_account_options(studio, monkeypatch, tmp_path):
    entries = [
        {"model": "sample", "displayName": "Sample", "inputModalities": ["text", "image"],
         "defaultReasoningEffort": "low", "isDefault": True,
         "supportedReasoningEfforts": [{"reasoningEffort": e} for e in ["low", "high", "max"]]},
        {"model": "text", "inputModalities": ["text"]},
    ]
    init = _start()[:3]
    init[2]["result"]["config"].update(model="sample", model_reasoning_effort="high")
    child, _ = _child(monkeypatch, tmp_path, *init, _reply(4, data=entries[:1], nextCursor="cursor"),
                      _reply(5, data=entries[1:]))
    catalog = studio.post("/api/studio/models/codex").json()
    assert catalog["defaultModel"] == "sample"
    assert catalog["models"][0]["defaultEffort"] == "high"
    assert not catalog["models"][1]["images"]
    assert b"thread/start" not in child.stdin.getvalue()
    child, _ = _child(monkeypatch, tmp_path, *init, _reply(4, data=entries),
                      _reply(5, thread={"id": "t"}), _reply(6, turn={"id": "turn"}),
                      _event("turn/completed", {"threadId": "t", "turn": {
                          "id": "turn", "status": "completed",
                          "items": [{"type": "agentMessage", "text": '{"page_1":"Ana"}'}]}}))
    assert resume_ai.transcribe("codex", ["data"], "sample", "max") == ["Ana"]
    turn = json.loads(child.stdin.getvalue().splitlines()[-1])["params"]
    assert turn["model"] == "sample" and turn["effort"] == "max"
    for model, effort in [("sample", "ultra"), ("text", None), ("missing", "low")]:
        child, _ = _child(monkeypatch, tmp_path, *init, _reply(4, data=entries))
        with pytest.raises(HTTPException, match="selection is unavailable"):
            resume_ai.transcribe("codex", ["data"], model, effort)
        assert b"turn/start" not in child.stdin.getvalue()
        child.kill.assert_called_once()
