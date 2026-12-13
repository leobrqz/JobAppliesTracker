from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core import security
from app.core.config import settings
from app.core.database import Base, build_engine, get_db
from app.main import app
from app.routes.extension import router as extension_router

# The parent wires this router in ``app.main`` during integration. Include it
# here too so this test file is self-contained and still passes before that.
if not any(
    getattr(route, "path", "").startswith("/api/extension") for route in app.routes
):
    app.include_router(extension_router)

UI_ORIGIN = "http://localhost:3000"
EXTENSION_ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    # Force the session-only path so tests never touch the real OS keyring.
    monkeypatch.setattr(security, "_load_keyring", lambda: None)
    monkeypatch.setattr(security, "_memory_digest", None)
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))

    engine = build_engine(f"sqlite:///{tmp_path / 'extension.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, base_url="http://127.0.0.1:8000") as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def _pair(client: TestClient) -> str:
    response = client.post("/api/extension/pairing", headers={"Origin": UI_ORIGIN})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["paired"] is True
    assert body["persistence"] == "session"
    assert body["token"].startswith("jat_ext_")
    return body["token"]


def _extension_headers(token: str, *, origin: str | None = EXTENSION_ORIGIN) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    if origin:
        headers["Origin"] = origin
    return headers


def test_pairing_lifecycle_keeps_token_out_of_status(client: TestClient):
    status = client.get("/api/extension/pairing", headers={"Origin": UI_ORIGIN})
    assert status.status_code == 200, status.text
    assert status.json() == {"paired": False, "persistence": None}

    token = _pair(client)

    status = client.get("/api/extension/pairing", headers={"Origin": UI_ORIGIN})
    assert status.status_code == 200
    assert status.json() == {"paired": True, "persistence": "session"}
    assert "token" not in status.json()

    revoke = client.delete("/api/extension/pairing", headers={"Origin": UI_ORIGIN})
    assert revoke.status_code == 200
    assert revoke.json() == {"paired": False, "persistence": None}

    health = client.get("/api/extension/health", headers=_extension_headers(token))
    assert health.status_code == 401


def test_pairing_requires_a_trusted_ui_origin(client: TestClient):
    no_origin = client.post("/api/extension/pairing")
    assert no_origin.status_code == 403

    untrusted = client.post(
        "/api/extension/pairing", headers={"Origin": "https://example.com"}
    )
    assert untrusted.status_code == 403

    status = client.get("/api/extension/pairing")
    assert status.status_code == 403

    trusted = client.get("/api/extension/pairing", headers={"Origin": UI_ORIGIN})
    assert trusted.status_code == 200


def test_ui_referer_paths_allow_writes_but_origin_stays_strict(client: TestClient):
    referer_headers = {
        "Referer": "http://localhost:3000/settings/security?panel=extension",
    }

    write = client.put(
        "/api/profile-about-me/",
        headers=referer_headers,
        json={"description": "Updated from the local settings page"},
    )
    assert write.status_code == 200, write.text

    pairing = client.post("/api/extension/pairing", headers=referer_headers)
    assert pairing.status_code == 200, pairing.text
    assert pairing.json()["paired"] is True

    path_in_origin = client.put(
        "/api/profile-about-me/",
        headers={"Origin": "http://localhost:3000/settings", **referer_headers},
        json={"description": "Should be rejected"},
    )
    assert path_in_origin.status_code == 403

    credentialed_origin = client.put(
        "/api/profile-about-me/",
        headers={"Origin": "http://user@localhost:3000"},
        json={"description": "Should be rejected"},
    )
    assert credentialed_origin.status_code == 403

    wrong_origin_port = client.put(
        "/api/profile-about-me/",
        headers={"Origin": "http://localhost:3001"},
        json={"description": "Should be rejected"},
    )
    assert wrong_origin_port.status_code == 403

    wrong_port = client.put(
        "/api/profile-about-me/",
        headers={"Referer": "http://localhost:3001/settings?panel=extension"},
        json={"description": "Should be rejected"},
    )
    assert wrong_port.status_code == 403

    credentialed = client.post(
        "/api/extension/pairing",
        headers={"Referer": "http://user@localhost:3000/settings?panel=extension"},
    )
    assert credentialed.status_code == 403


def test_extension_cannot_manage_pairing_even_with_a_token(client: TestClient):
    blocked = client.post(
        "/api/extension/pairing", headers={"Origin": EXTENSION_ORIGIN}
    )
    assert blocked.status_code == 403

    token = _pair(client)
    blocked = client.post(
        "/api/extension/pairing", headers=_extension_headers(token)
    )
    assert blocked.status_code == 403

    status = client.get("/api/extension/pairing", headers=_extension_headers(token))
    assert status.status_code == 403


def test_health_requires_token_and_loopback_host(client: TestClient):
    token = _pair(client)

    anonymous = client.get(
        "/api/extension/health", headers={"Origin": EXTENSION_ORIGIN}
    )
    assert anonymous.status_code == 401

    # Extensions often omit Origin on a GET; the bearer token still applies.
    no_origin = client.get("/api/extension/health", headers=_extension_headers(token, origin=None))
    assert no_origin.status_code == 200
    assert no_origin.json() == {
        "ok": True,
        "paired": True,
        "service": "JobAppliesTracker",
    }

    wrong_origin = client.get(
        "/api/extension/health",
        headers=_extension_headers(token, origin="https://example.com"),
    )
    assert wrong_origin.status_code == 403

    wrong_host = client.get(
        "/api/extension/health",
        headers={**_extension_headers(token), "Host": "public.example.com"},
    )
    assert wrong_host.status_code == 403

    wildcard_host = client.get(
        "/api/extension/health",
        headers={**_extension_headers(token), "Host": "0.0.0.0:8000"},
    )
    assert wildcard_host.status_code == 403

    userinfo_host = client.get(
        "/api/extension/health",
        headers={**_extension_headers(token), "Host": "example.com@127.0.0.1:8000"},
    )
    assert userinfo_host.status_code == 403

    malformed_extension_origin = client.get(
        "/api/extension/health",
        headers=_extension_headers(token, origin="chrome-extension://abcdefghijklmnopqrstuvwxyzabcdef.attacker"),
    )
    assert malformed_extension_origin.status_code == 403


def test_extension_allowlist_is_explicit(client: TestClient):
    token = _pair(client)
    headers = _extension_headers(token)

    allowed = client.get("/api/resumes/", headers=headers)
    assert allowed.status_code == 200
    assert allowed.json() == []

    # A saved application is returned by POST/PATCH, so the extension has no
    # reason to read one directly.
    assert security._is_extension_path_allowed("GET", "/api/applications/12") is False
    assert security._is_extension_path_allowed("PATCH", "/api/applications/12") is True
    assert security._is_extension_path_allowed("GET", "/api/resumes/12/download") is True
    assert security._is_extension_path_allowed("GET", "/api/resumes/12") is False

    denied = client.get("/api/applications/12", headers=headers)
    assert denied.status_code == 403
    assert "not available" in denied.json()["detail"]

    denied = client.get("/api/companies/", headers=headers)
    assert denied.status_code == 403


def test_match_uses_extension_description_string(client: TestClient):
    token = _pair(client)
    headers = _extension_headers(token, origin=None)

    update = client.put(
        "/api/profile-about-me/",
        json={"description": "Python FastAPI SQL Docker Kubernetes"},
    )
    assert update.status_code == 200, update.text

    response = client.post(
        "/api/extension/match",
        headers=headers,
        json={
            "description": "Requirements\nPython\nFastAPI\nSQL\nDocker\nKubernetes",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "profile"
    assert body["resume_id"] is None
    assert body["total_terms"] >= 5
    assert {"Python", "FastAPI", "SQL", "Docker", "Kubernetes"} <= set(
        body["matched"]
    )
    assert body["missing"] == []
    assert body["score"] == body["coverage"] == 100

    # A blank job_description must not shadow a usable description value.
    response = client.post(
        "/api/extension/match",
        headers=headers,
        json={
            "job_description": "   ",
            "description": "<h2>Requirements</h2><p>Python FastAPI SQL Docker Kubernetes</p>",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["score"] == 100


def test_match_requires_token_and_meaningful_input(client: TestClient):
    token = _pair(client)
    headers = _extension_headers(token, origin=None)

    anonymous = client.post(
        "/api/extension/match", json={"description": "Python FastAPI"}
    )
    assert anonymous.status_code == 401

    empty = client.post("/api/extension/match", headers=headers, json={})
    assert empty.status_code == 422

    blank = client.post(
        "/api/extension/match",
        headers=headers,
        json={"job_description": "   ", "description": "  "},
    )
    assert blank.status_code == 422

    missing_resume = client.post(
        "/api/extension/match",
        headers=headers,
        json={"description": "Python FastAPI", "resume_id": 9999},
    )
    assert missing_resume.status_code == 404

    # No profile content and no resume: explain what is missing instead of
    # returning a meaningless score.
    empty_profile = client.post(
        "/api/extension/match",
        headers=headers,
        json={"description": "Python FastAPI"},
    )
    assert empty_profile.status_code == 422
    assert "profile" in empty_profile.json()["detail"].lower()
