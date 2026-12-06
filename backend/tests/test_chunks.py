from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_create_document_chunks_with_provenance() -> None:
    project_response = client.post("/api/v1/projects", json={"name": "Chunk Demo"})
    project_id = project_response.json()["id"]

    source_response = client.post(
        "/api/v1/sources",
        json={
            "project_id": project_id,
            "name": "chunk-source",
            "source_type": "text",
            "location": "./data/chunks.txt",
        },
    )
    source_id = source_response.json()["id"]

    document_response = client.post(
        "/api/v1/documents",
        json={
            "project_id": project_id,
            "source_id": source_id,
            "title": "Chunked Document",
            "content_type": "text",
            "content": "A" * 300,
            "source_timestamp": "2026-10-15T10:00:00Z",
        },
    )
    document_id = document_response.json()["id"]

    response = client.post(
        f"/api/v1/documents/{document_id}/chunks",
        json={"chunk_size": 100, "overlap": 20},
    )

    assert response.status_code == 201
    payload = response.json()
    assert len(payload) == 4
    assert payload[0]["chunk_index"] == 0
    assert payload[0]["project_id"] == project_id
    assert payload[0]["source_id"] == source_id
    assert payload[0]["document_id"] == document_id
    assert payload[0]["document_version_id"] == document_response.json()["versions"][0]["id"]
    assert payload[0]["source_uri"] == "./data/chunks.txt"
    assert payload[0]["content_sha256"]


def test_list_chunks_is_project_document_scoped() -> None:
    project_response = client.post("/api/v1/projects", json={"name": "Chunk Scope Demo"})
    project_id = project_response.json()["id"]
    source_response = client.post(
        "/api/v1/sources",
        json={"project_id": project_id, "name": "scope-source", "source_type": "text"},
    )
    document_response = client.post(
        "/api/v1/documents",
        json={
            "project_id": project_id,
            "source_id": source_response.json()["id"],
            "title": "Scoped Document",
            "content_type": "text",
            "content": "Alpha beta gamma",
        },
    )

    create_response = client.post(
        f"/api/v1/documents/{document_response.json()['id']}/chunks",
        json={"chunk_size": 10, "overlap": 0},
    )
    assert create_response.status_code == 201

    list_response = client.get(f"/api/v1/documents/{document_response.json()['id']}/chunks")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 2
