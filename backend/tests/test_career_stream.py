"""Integration coverage for the streamed career assistant.

The model boundary is replaced with pydantic-ai's TestModel or a hand-written
async generator, so no provider key or network access is needed.
"""
import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.ai.agents import career
from app.ai.streaming.chat import stream
from app.core.config import settings
from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.application import Application
from app.models.assistant import Turn
from app.models.profile_skill import SkillItem
from app.services import assistant, resume_ai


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


@pytest.fixture(autouse=True)
def provider_selection(monkeypatch):
    """Provider configuration is orthogonal to the stream contract and no key exists."""

    monkeypatch.setattr(resume_ai, "selection",
                        lambda *_args, **_kwargs: ("test-key", "test-model"), raising=False)


def chunks(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
    parsed = []
    for line in response.iter_lines():
        if isinstance(line, bytes):
            line = line.decode()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload and payload != "[DONE]":
            parsed.append(json.loads(payload))
    errors = [event for event in parsed if event.get("type") == "error"]
    assert not errors, json.dumps(errors)
    return parsed


def stream_chat(c, payload):
    with c.stream("POST", "/api/assistant/stream", json=payload) as response:
        return chunks(response)


def streamed_text(events):
    return "".join(event.get("delta", "") for event in events
                   if event.get("type") == "text-delta")


def data_chunk(events, name):
    values = [event["data"] for event in events if event.get("type") == f"data-{name}"]
    assert values, f"missing data-{name}"
    return values[-1]


def message(text):
    return {"role": "user", "parts": [{"type": "text", "text": text}]}


def test_streamed_reply_persists_and_reuses_history(client, monkeypatch):
    c, _ = client
    answers = iter(["First streamed reply.", "Second streamed reply."])

    @asynccontextmanager
    async def fake_open_model(_data):
        from pydantic_ai.models.test import TestModel
        yield TestModel(custom_output_text=next(answers), call_tools=[]), {}

    monkeypatch.setattr(career, "open_model", fake_open_model)
    request = {"provider": "openai", "model": "test-model"}

    first = stream_chat(c, {**request, "messages": [message("Where am I?")]})
    assert streamed_text(first) == "First streamed reply."
    types = {event.get("type") for event in first}
    assert {"start", "text-start", "text-delta", "text-end", "finish"} <= types
    result = data_chunk(first, "turns")
    turn = result["turns"][0]
    assert turn["answer"] == "First streamed reply." and turn["state"] == "answered"
    thread = result["thread"]

    saved = c.get(f"/api/assistant/threads/{thread}").json()
    assert [(row["question"], row["answer"]) for row in saved] == [
        ("Where am I?", "First streamed reply.")]

    second = stream_chat(c, {**request, "thread": thread, "messages": [message("And now?")]})
    assert streamed_text(second) == "Second streamed reply."
    assert data_chunk(second, "turns")["thread"] == thread

    saved = c.get(f"/api/assistant/threads/{thread}").json()
    assert [row["question"] for row in saved] == ["Where am I?", "And now?"]
    assert [row["answer"] for row in saved] == ["First streamed reply.", "Second streamed reply."]


def test_metrics_multiple_proposals_approval_and_branch(client, monkeypatch):
    c, sessions = client
    private = "Private salary expectation 987654."
    shared = "Chat fact about leading migrations."
    assert c.post("/api/assistant/notes", json={"text": private, "scope": "private"}).status_code == 200
    assert c.post("/api/assistant/notes", json={"text": shared, "scope": "chat"}).status_code == 200
    seen = {}

    async def fake_run(workspace):
        seen["knowledge"] = await workspace.invoke("knowledge", {"query": "salary migrations"})
        seen["metrics"] = await workspace.invoke("metrics", {})
        seen["notes"] = list(workspace.context["notes"])
        await workspace.invoke("save_job", {"role": "Engineer", "company": "Acme"})
        await workspace.invoke("skill", {"group": "Languages", "name": "Rust"})
        yield "text", "I prepared two changes for review."
        yield "usage", {"input_tokens": 11, "output_tokens": 7, "cost_usd": None}

    monkeypatch.setattr(career, "run", fake_run)
    result = stream_chat(c, {"provider": "openai", "model": "test-model",
                             "messages": [message("Save Acme and add Rust.")]})
    assert streamed_text(result) == "I prepared two changes for review."

    # Private notes never reach the model-facing knowledge result or context.
    assert "987654" not in json.dumps(seen["knowledge"])
    assert "987654" not in json.dumps(seen["notes"])
    assert any(shared in note["text"] for note in seen["notes"])

    metrics = data_chunk(result, "metrics")
    assert metrics["total_saved"] == 0 and metrics["total_applications"] == 0

    payload = data_chunk(result, "turns")
    turns = payload["turns"]
    assert [turn["state"] for turn in turns] == ["pending", "pending"]
    assert [turn["proposal"]["action"] for turn in turns] == ["save_job", "skill"]
    assert [turn["version"] for turn in turns] == [1, 1]
    assert turns[0]["extra"]["usage"]["input_tokens"] == 11
    thread, first, second = payload["thread"], turns[0], turns[1]

    # A branch may quote a pending proposal's text but must not copy write authority.
    branch = c.post(f"/api/assistant/threads/{thread}/fork",
                    json={"turn_id": first["id"], "include": True})
    assert branch.status_code == 200
    copied = branch.json()["turns"]
    assert len(copied) == 1
    assert copied[0]["state"] == "answered" and copied[0]["proposal"] is None
    assert c.post(f"/api/assistant/turns/{copied[0]['id']}/apply").status_code == 409

    applied = c.post(f"/api/assistant/turns/{first['id']}/apply")
    assert applied.status_code == 200 and applied.json()["version"] == 2
    assert c.post(f"/api/assistant/turns/{first['id']}/apply").status_code == 409

    assert c.post(f"/api/assistant/turns/{second['id']}/apply").status_code == 200
    assert c.post(f"/api/assistant/turns/{second['id']}/apply").status_code == 409
    with sessions() as db:
        assert db.query(Application).count() == 1
        assert db.query(SkillItem).count() == 1


def test_closing_the_stream_cancels_the_agent_run(client, monkeypatch):
    _, sessions = client
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def slow_run(_workspace):
        started.set()
        try:
            yield "text", "Partial"
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr(career, "run", slow_run)

    async def scenario():
        with sessions() as db:
            question = assistant.Question(question="Cancel this", provider="openai", model="test-model")
            streamed = stream(db, question)
            try:
                while True:
                    chunk = await asyncio.wait_for(streamed.__anext__(), 2)
                    if '"text-delta"' in chunk:
                        break
                assert started.is_set()
            finally:
                await asyncio.wait_for(streamed.aclose(), 2)

    asyncio.run(scenario())
    assert stopped.is_set()
    with sessions() as db:
        assert db.query(Turn).count() == 0


def test_stream_rejects_invalid_messages(client):
    c, sessions = client
    invalid = [
        ({"provider": "openai", "messages": [{"role": "assistant", "parts": [message("Hi")["parts"][0]]}]},
         "user message"),
        ({"provider": "openai", "messages": [message("   ")]}, "12,000"),
        ({"provider": "openai", "question": "x" * 12001}, "12,000"),
        ({"provider": "openai", "messages": [message("This one is stale")] * 101}, "100"),
    ]
    for payload, detail in invalid:
        response = c.post("/api/assistant/stream", json=payload)
        assert response.status_code == 422
        assert detail in response.text
    with sessions() as db:
        assert db.query(Turn).count() == 0
