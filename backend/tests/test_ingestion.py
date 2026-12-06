import hashlib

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


def test_create_source() -> None:
    project_response = client.post("/api/v1/projects", json={"name": "Ingestion Demo", "description": "Phase 2"})
    project_id = project_response.json()["id"]

    response = client.post(
        "/api/v1/sources",
        json={
            "project_id": project_id,
            "name": "customer-policy",
            "source_type": "text",
            "location": "./data/customer-policy.txt",
            "source_metadata": {"ingestion": "manual"},
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["name"] == "customer-policy"
    assert payload["project_id"] == project_id


def test_create_document_and_version() -> None:
    project_response = client.post("/api/v1/projects", json={"name": "Doc Demo", "description": "Phase 2"})
    project_id = project_response.json()["id"]

    source_response = client.post(
        "/api/v1/sources",
        json={
            "project_id": project_id,
            "name": "customer-status",
            "source_type": "json",
            "location": "./data/customer-status.json",
            "source_metadata": {"format": "json"},
        },
    )
    source_id = source_response.json()["id"]

    response = client.post(
        "/api/v1/documents",
        json={
            "project_id": project_id,
            "source_id": source_id,
            "title": "Customer Status",
            "content_type": "json",
            "content": '{ "status": "active", "customer_id": "C-101" }',
            "source_timestamp": "2026-10-15T10:00:00Z",
            "metadata": {"origin": "customer-db"},
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["title"] == "Customer Status"
    assert payload["project_id"] == project_id
    assert payload["source_id"] == source_id
    normalized_content = '{"customer_id":"C-101","status":"active"}'
    assert payload["content"] == normalized_content
    assert payload["source_uri"] == "./data/customer-status.json"
    assert payload["content_sha256"] == hashlib.sha256(normalized_content.encode()).hexdigest()
    assert len(payload["versions"]) >= 1
    version = payload["versions"][0]
    assert version["source_uri"] == "./data/customer-status.json"
    assert version["content_sha256"] == payload["content_sha256"]
    assert version["metadata"] == {"origin": "customer-db"}


def test_reject_invalid_json_document() -> None:
    project_response = client.post("/api/v1/projects", json={"name": "Invalid JSON Demo"})
    project_id = project_response.json()["id"]
    source_response = client.post(
        "/api/v1/sources",
        json={"project_id": project_id, "name": "invalid-json", "source_type": "json"},
    )

    response = client.post(
        "/api/v1/documents",
        json={
            "project_id": project_id,
            "source_id": source_response.json()["id"],
            "title": "Invalid JSON",
            "content_type": "json",
            "content": '{"missing": }',
        },
    )

    assert response.status_code == 422


def test_normalize_text_line_endings() -> None:
    project_response = client.post("/api/v1/projects", json={"name": "Text Normalize Demo"})
    project_id = project_response.json()["id"]
    source_response = client.post(
        "/api/v1/sources",
        json={"project_id": project_id, "name": "notes", "source_type": "text"},
    )

    response = client.post(
        "/api/v1/documents",
        json={
            "project_id": project_id,
            "source_id": source_response.json()["id"],
            "title": "Notes",
            "content_type": "text",
            "content": "Line one\r\nLine two\rLine three",
        },
    )

    assert response.status_code == 201
    assert response.json()["content"] == "Line one\nLine two\nLine three"
