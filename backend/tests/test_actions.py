import asyncio
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.job_platform import JobPlatform

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path: Path):
    engine = build_engine(f"sqlite:///{tmp_path / 'actions.db'}")
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)

    with TestingSession() as db:
        db.add(JobPlatform(name="Direct", registered_at=datetime(2026, 1, 1)))
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def _application(client: TestClient, **overrides) -> dict:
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


def _action(client: TestClient, application_id: int, **overrides) -> dict:
    payload = {
        "application_id": application_id,
        "title": "Send salary expectation",
        "priority": "high",
        "due_at": "2026-12-15T23:59:00",
        "remind_at": "2026-12-14T09:00:00",
        "checklist": ["Review CV", "Send email"],
    }
    payload.update(overrides)
    response = client.post("/api/actions/", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _contact(client: TestClient, application_id: int, **overrides) -> dict:
    payload = {
        "application_id": application_id,
        "name": "Ana Recruiter",
        "role": "recruiter",
        "email": "ana@acme.test",
        "linkedin_url": "https://linkedin.com/in/ana",
    }
    payload.update(overrides)
    response = client.post("/api/contacts/", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_action_with_deadline_reminder_and_checklist(client: TestClient):
    application = _application(client)
    action = _action(client, application["id"])

    assert action["priority"] == "high"
    assert action["status"] == "open"
    assert action["due_at"].startswith("2026-12-15T23:59")
    assert [item["label"] for item in action["checklist"]] == ["Review CV", "Send email"]
    assert [item["done"] for item in action["checklist"]] == [False, False]

    listing = client.get("/api/actions/", params={"application_id": application["id"]})
    assert listing.status_code == 200
    assert [row["id"] for row in listing.json()] == [action["id"]]


def test_action_validation_rejects_bad_deadline_and_status(client: TestClient):
    application = _application(client)

    late_reminder = client.post(
        "/api/actions/",
        json={
            "application_id": application["id"],
            "title": "Call",
            "due_at": "2026-12-15T10:00:00",
            "remind_at": "2026-12-15T11:00:00",
        },
    )
    assert late_reminder.status_code == 422

    blank = client.post(
        "/api/actions/", json={"application_id": application["id"], "title": "   "}
    )
    assert blank.status_code == 422

    bad_status = client.post(
        "/api/actions/",
        json={"application_id": application["id"], "title": "Call", "status": "sleeping"},
    )
    assert bad_status.status_code == 422

    unknown_application = client.post(
        "/api/actions/", json={"application_id": 999, "title": "Call"}
    )
    assert unknown_application.status_code == 404


def test_action_status_done_sets_and_clears_completed_at(client: TestClient):
    application = _application(client)
    action = _action(client, application["id"])
    assert action["completed_at"] is None

    done = client.patch(f"/api/actions/{action['id']}", json={"status": "done"})
    assert done.status_code == 200
    assert done.json()["completed_at"] is not None

    reopened = client.patch(f"/api/actions/{action['id']}", json={"status": "open"})
    assert reopened.status_code == 200
    assert reopened.json()["completed_at"] is None


def test_overdue_filter_matches_open_actions_only(client: TestClient):
    application = _application(client)
    past = (datetime.now() - timedelta(days=2)).isoformat()
    future = (datetime.now() + timedelta(days=2)).isoformat()
    overdue = _action(client, application["id"], title="Overdue", due_at=past, remind_at=None)
    _action(client, application["id"], title="Future", due_at=future, remind_at=None)
    _action(client, application["id"], title="Closed", due_at=past, remind_at=None, status="done")

    rows = client.get("/api/actions/", params={"overdue": True}).json()
    assert [row["id"] for row in rows] == [overdue["id"]]


def test_contact_crud_and_validation(client: TestClient):
    application = _application(client)
    contact = _contact(client, application["id"])
    assert contact["email"] == "ana@acme.test"

    bad_email = client.post(
        "/api/contacts/", json={"application_id": application["id"], "name": "X", "email": "nope"}
    )
    assert bad_email.status_code == 422

    unsafe_url = client.post(
        "/api/contacts/",
        json={
            "application_id": application["id"],
            "name": "X",
            "linkedin_url": "javascript:alert(1)",
        },
    )
    assert unsafe_url.status_code == 422

    patched = client.patch(f"/api/contacts/{contact['id']}", json={"role": "hiring manager"})
    assert patched.status_code == 200
    assert patched.json()["role"] == "hiring manager"

    found = client.get("/api/contacts/", params={"application_id": application["id"]}).json()
    assert [row["id"] for row in found] == [contact["id"]]

    deleted = client.delete(f"/api/contacts/{contact['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/contacts/{contact['id']}").status_code == 404


def test_action_contact_must_belong_to_the_same_application(client: TestClient):
    first = _application(client, job_title="First")
    second = _application(client, company="Globex", job_title="Second")
    contact = _contact(client, second["id"])

    rejected = client.post(
        "/api/actions/",
        json={"application_id": first["id"], "title": "Call", "contact_id": contact["id"]},
    )
    assert rejected.status_code == 400
    assert "contact does not belong" in rejected.json()["detail"]

    action = _action(client, first["id"])
    assert action["contact_id"] is None


def test_deleting_a_contact_unlinks_actions_without_deleting_them(client: TestClient):
    application = _application(client)
    contact = _contact(client, application["id"])
    action = _action(client, application["id"], contact_id=contact["id"])

    assert client.delete(f"/api/contacts/{contact['id']}").status_code == 204

    still_there = client.get(f"/api/actions/{action['id']}")
    assert still_there.status_code == 200
    assert still_there.json()["contact_id"] is None


def test_checklist_crud_and_action_scoping(client: TestClient):
    first = _application(client, job_title="First")
    second = _application(client, company="Globex", job_title="Second")
    action = _action(client, first["id"], checklist=[])
    other = _action(client, second["id"], checklist=[])

    added = client.post(
        f"/api/actions/{action['id']}/checklist", json={"label": "Prepare portfolio"}
    )
    assert added.status_code == 201
    item = added.json()

    ticked = client.patch(
        f"/api/actions/{action['id']}/checklist/{item['id']}", json={"done": True}
    )
    assert ticked.status_code == 200
    assert ticked.json()["done"] is True

    wrong_action = client.patch(
        f"/api/actions/{other['id']}/checklist/{item['id']}", json={"done": False}
    )
    assert wrong_action.status_code == 404

    deleted = client.delete(f"/api/actions/{action['id']}/checklist/{item['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/actions/{action['id']}/checklist").json() == []


def test_deleting_an_application_cascades_actions_and_contacts(client: TestClient):
    application = _application(client)
    action = _action(client, application["id"])
    contact = _contact(client, application["id"])

    deleted = client.delete(f"/api/applications/{application['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/actions/{action['id']}").status_code == 404
    assert client.get(f"/api/contacts/{contact['id']}").status_code == 404
    assert client.get("/api/actions/").json() == []
    assert client.get("/api/contacts/").json() == []


def test_cli_action_contact_checklist_flow(cli):
    created = cli("add", "--role", "Analista", "--company", "Initech", "--json")
    application = json.loads(created.stdout)

    contact = cli(
        "contact-add",
        "--application-id",
        str(application["id"]),
        "--name",
        "Bruno",
        "--email",
        "bruno@initech.test",
        "--json",
    )
    assert contact.returncode == 0, contact.stderr
    contact_id = json.loads(contact.stdout)["id"]

    added = cli(
        "action-add",
        "--application-id",
        str(application["id"]),
        "--title",
        "Confirmar entrevista",
        "--due",
        "2026-12-20",
        "--priority",
        "alta",
        "--contact-id",
        str(contact_id),
        "--check",
        "Separar documentos",
        "--json",
    )
    assert added.returncode == 0, added.stderr
    action = json.loads(added.stdout)
    assert action["priority"] == "high"
    assert action["due_at"].startswith("2026-12-20T23:59")
    assert action["contact_id"] == contact_id
    assert len(action["checklist"]) == 1

    listed = json.loads(cli("actions", "--application-id", str(application["id"]), "--json").stdout)
    assert [row["id"] for row in listed] == [action["id"]]

    item_id = action["checklist"][0]["id"]
    ticked = cli("checklist-edit", str(action["id"]), str(item_id), "--done", "--json")
    assert ticked.returncode == 0, ticked.stderr
    assert json.loads(ticked.stdout)["done"] is True

    done = cli("action-done", str(action["id"]), "--json")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["completed_at"] is not None

    refused = cli("action-rm", str(action["id"]))
    assert refused.returncode == 2

    removed = cli("action-rm", str(action["id"]), "--yes", "--json")
    assert removed.returncode == 0, removed.stderr
    assert json.loads(cli("actions", "--json").stdout) == []


def test_mcp_action_and_contact_tools(sqlite_db: Path):
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={**os.environ, "DATABASE_URL": f"sqlite:///{sqlite_db}"},
        cwd=str(BACKEND_DIR),
    )

    async def scenario():
        async with Client(params) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {
                "list_actions",
                "get_action",
                "create_action",
                "update_action",
                "delete_action",
                "add_checklist_item",
                "update_checklist_item",
                "delete_checklist_item",
                "list_contacts",
                "create_contact",
                "update_contact",
                "delete_contact",
            } <= tools

            created_app = await client.call_tool(
                "create_application", {"role": "Developer", "company": "Acme"}
            )
            application_id = json.loads(created_app.content[0].text)["id"]

            contact = await client.call_tool(
                "create_contact",
                {
                    "application_id": application_id,
                    "name": "Carla",
                    "email": "carla@acme.test",
                },
            )
            assert contact.is_error is False, contact.content
            contact_id = json.loads(contact.content[0].text)["id"]

            action = await client.call_tool(
                "create_action",
                {
                    "application_id": application_id,
                    "title": "Send portfolio",
                    "due_at": "2026-12-18",
                    "remind_at": "2026-12-17T09:00:00",
                    "contact_id": contact_id,
                    "checklist": ["Export PDF"],
                },
            )
            assert action.is_error is False, action.content
            payload = json.loads(action.content[0].text)
            assert payload["due_at"].startswith("2026-12-18T23:59")
            assert payload["contact"]["name"] == "Carla"

            ticked = await client.call_tool(
                "update_checklist_item",
                {
                    "action_id": payload["id"],
                    "item_id": payload["checklist"][0]["id"],
                    "done": True,
                },
            )
            assert ticked.is_error is False, ticked.content

            done = await client.call_tool(
                "update_action", {"action_id": payload["id"], "status": "done"}
            )
            assert json.loads(done.content[0].text)["completed_at"] is not None

            invalid = await client.call_tool(
                "create_action",
                {
                    "application_id": application_id,
                    "title": "Bad",
                    "due_at": "2026-12-18T10:00:00",
                    "remind_at": "2026-12-18T11:00:00",
                },
            )
            assert invalid.is_error is True

    asyncio.run(scenario())
