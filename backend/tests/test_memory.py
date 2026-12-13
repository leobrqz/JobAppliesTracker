"""Privacy and cache lifecycle coverage for opt-in career memory."""
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.ai.memory import embeddings
from app.core.config import settings
from app.core.database import Base, build_engine, get_db
from app.main import app
from app.models.memory_index import MemoryIndex
from app.services import knowledge


def client_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    engine = build_engine(f"sqlite:///{tmp_path / 'workspace.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)

    def local_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = local_db
    return TestClient(app, base_url="http://localhost"), sessions, engine


def test_private_memory_never_indexes_or_enters_shared_retrieval(tmp_path, monkeypatch):
    client, sessions, engine = client_fixture(tmp_path, monkeypatch)
    embedded = []
    monkeypatch.setattr(embeddings, "configured", lambda: True)
    monkeypatch.setattr(embeddings, "embed", lambda texts: embedded.append(list(texts)) or [[1.0, 0.0] for _ in texts])
    try:
        private = client.post("/api/memory/notes", json={
            "text": "Private marker 734921 and compensation detail.",
            "kind": "historical",
            "scope": "private",
        }).json()
        chat = client.post("/api/memory/notes", json={
            "text": "Shared chat note about interview preparation.",
            "kind": "professional",
            "scope": "chat",
        }).json()
        resume = client.post("/api/memory/notes", json={
            "text": "Resume note about project delivery.",
            "kind": "professional",
            "scope": "resume",
        }).json()

        assert client.post(f"/api/memory/notes/{private['id']}/index").status_code == 409
        assert embedded == []
        assert client.put("/api/memory/preferences", json={"semantic": True}).status_code == 200
        search = client.get("/api/memory/search", params={
            "q": "734921", "semantic": "true",
        })
        assert search.status_code == 200
        assert all("734921" not in item["text"] for item in search.json()["items"])
        assert embedded == []  # No shared vectors exist, so the private marker is not sent out.

        with sessions() as db:
            chat_rows = knowledge.relevant(db, "interview preparation", resume=False)
            resume_rows = knowledge.relevant(db, "project delivery", resume=True)
        assert chat["id"] in {row.id for row in chat_rows}
        assert private["id"] not in {row.id for row in chat_rows}
        assert resume["id"] in {row.id for row in resume_rows}
        assert chat["id"] not in {row.id for row in resume_rows}
        assert private["id"] not in {row.id for row in resume_rows}
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_editing_or_deleting_memory_invalidates_opt_in_vector(tmp_path, monkeypatch):
    client, sessions, engine = client_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(embeddings, "configured", lambda: True)
    monkeypatch.setattr(embeddings, "embed", lambda texts: [[0.2, 0.8] for _ in texts])
    try:
        note = client.post("/api/memory/notes", json={
            "text": "Built reporting automation for operations.",
            "kind": "achievement",
            "scope": "chat",
        }).json()
        indexed = client.post(f"/api/memory/notes/{note['id']}/index")
        assert indexed.status_code == 200
        assert client.get("/api/memory/notes").json()[0]["indexed"] is True
        with sessions() as db:
            assert db.query(MemoryIndex).filter_by(memory_id=note["id"]).count() == 1

        edited = client.put(
            f"/api/memory/notes/{note['id']}?version=1",
            json={"text": "Private version of reporting automation.", "kind": "achievement", "scope": "private"},
        )
        assert edited.status_code == 200
        assert edited.json()["version"] == 2 and edited.json()["indexed"] is False
        with sessions() as db:
            assert db.query(MemoryIndex).filter_by(memory_id=note["id"]).count() == 0
        assert client.post(f"/api/memory/notes/{note['id']}/index").status_code == 409

        deleted = client.delete(f"/api/memory/notes/{note['id']}?version=2")
        assert deleted.status_code == 200
        with sessions() as db:
            assert db.query(MemoryIndex).filter_by(memory_id=note["id"]).count() == 0
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
