from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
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


def ingest_document(project_name: str, source_name: str, content: str) -> tuple[str, str]:
    project = client.post("/api/v1/projects", json={"name": project_name}).json()
    source = client.post("/api/v1/sources", json={
        "project_id": project["id"], "name": source_name, "source_type": "text"
    }).json()
    document = client.post("/api/v1/documents", json={
        "project_id": project["id"],
        "source_id": source["id"],
        "title": source_name,
        "content_type": "text",
        "content": content,
    }).json()
    return project["id"], document["id"]


def test_embedding_retrieval_and_context_package() -> None:
    project_id, document_id = ingest_document(
        "Retrieval Demo",
        "status-guide",
        "Customer status policy. Active customers receive priority support. Cancelled customers are archived.",
    )
    chunks = client.post(
        f"/api/v1/documents/{document_id}/chunks",
        json={"chunk_size": 60, "overlap": 10},
    )
    assert chunks.status_code == 201

    embedded = client.post(f"/api/v1/documents/{document_id}/embeddings")
    assert embedded.status_code == 201
    assert embedded.json()["created"] >= 1

    package = client.post("/api/v1/context-packages", json={
        "project_id": project_id,
        "query": "active customer support",
        "limit": 3,
    })
    assert package.status_code == 201
    payload = package.json()
    assert payload["project_id"] == project_id
    assert payload["query"] == "active customer support"
    assert len(payload["items"])

    item = payload["items"][0]
    assert item["project_id"] == project_id
    assert item["document_id"] == document_id
    assert item["document_version_id"]
    assert item["source_id"]
    assert item["content"]

    inspected = client.get(f"/api/v1/context-packages/{payload['id']}")
    assert inspected.status_code == 200
    assert inspected.json()["id"] == payload["id"]

    listed = client.get("/api/v1/context-packages", params={"project_id": project_id})
    assert listed.status_code == 200
    assert payload["id"] in [entry["id"] for entry in listed.json()]


def test_retrieval_is_project_isolated() -> None:
    project_a, document_a = ingest_document("Project A", "source-a", "Alpha launch status and billing account")
    project_b, document_b = ingest_document("Project B", "source-b", "Beta launch status and security account")

    client.post(f"/api/v1/documents/{document_a}/chunks", json={"chunk_size": 40, "overlap": 0})
    client.post(f"/api/v1/documents/{document_b}/chunks", json={"chunk_size": 40, "overlap": 0})
    client.post(f"/api/v1/documents/{document_a}/embeddings")
    client.post(f"/api/v1/documents/{document_b}/embeddings")

    package = client.post("/api/v1/context-packages", json={
        "project_id": project_a,
        "query": "beta security",
        "limit": 5,
    }).json()

    assert all(item["project_id"] == project_a for item in package["items"])
    assert all(item["document_id"] == document_a for item in package["items"])
