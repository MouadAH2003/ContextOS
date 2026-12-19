from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    previous_override = app.dependency_overrides.get(get_db)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()


def test_sources_and_documents_filter_by_project_id(client: TestClient) -> None:
    proj_a = client.post("/api/v1/projects", json={"name": "Filter Project A"}).json()
    proj_b = client.post("/api/v1/projects", json={"name": "Filter Project B"}).json()

    src_a = client.post(
        "/api/v1/sources",
        json={"project_id": proj_a["id"], "name": "src-a", "source_type": "text"},
    ).json()
    src_b = client.post(
        "/api/v1/sources",
        json={"project_id": proj_b["id"], "name": "src-b", "source_type": "text"},
    ).json()

    doc_a = client.post(
        "/api/v1/documents",
        json={
            "project_id": proj_a["id"],
            "source_id": src_a["id"],
            "title": "Doc A",
            "content_type": "text",
            "content": "Alpha",
        },
    ).json()
    doc_b = client.post(
        "/api/v1/documents",
        json={
            "project_id": proj_b["id"],
            "source_id": src_b["id"],
            "title": "Doc B",
            "content_type": "text",
            "content": "Beta",
        },
    ).json()

    sources_a = client.get("/api/v1/sources", params={"project_id": proj_a["id"]})
    assert sources_a.status_code == 200
    assert [entry["id"] for entry in sources_a.json()] == [src_a["id"]]

    docs_a = client.get("/api/v1/documents", params={"project_id": proj_a["id"]})
    assert docs_a.status_code == 200
    assert [entry["id"] for entry in docs_a.json()] == [doc_a["id"]]

    assert client.get("/api/v1/sources", params={"project_id": "missing"}).status_code == 404
    assert client.get("/api/v1/documents", params={"project_id": "missing"}).status_code == 404

    # Unfiltered listing remains supported
    all_docs = client.get("/api/v1/documents")
    assert all_docs.status_code == 200
    assert {doc_a["id"], doc_b["id"]} <= {entry["id"] for entry in all_docs.json()}


def test_cors_allows_local_frontend_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code in (200, 204)
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
