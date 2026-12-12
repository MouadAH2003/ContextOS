from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.document import Document
from app.models.retrieval import ContextItem, ContextPackage
from app.models.validation import ValidationRun
from app.services.validation import evaluate_context_package


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    yield TestingSessionLocal
    engine.dispose()


@pytest.fixture()
def client(db_session_factory):
    previous_override = app.dependency_overrides.get(get_db)

    def override_get_db():
        db = db_session_factory()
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


def _make_package_with_items(
    client: TestClient,
    *,
    project_name: str,
    source_name: str,
    location: str | None = "./data/policy.txt",
    source_uri: str | None = None,
    source_timestamp: str | None = "2026-10-15T10:00:00Z",
    content: str = "Active customers receive priority support.",
    query: str = "active customer support",
) -> dict:
    project = client.post("/api/v1/projects", json={"name": project_name}).json()
    source = client.post(
        "/api/v1/sources",
        json={
            "project_id": project["id"],
            "name": source_name,
            "source_type": "text",
            "location": location,
        },
    ).json()
    doc_payload: dict = {
        "project_id": project["id"],
        "source_id": source["id"],
        "title": f"{source_name} doc",
        "content_type": "text",
        "content": content,
    }
    if source_uri is not None:
        doc_payload["source_uri"] = source_uri
    if source_timestamp is not None:
        doc_payload["source_timestamp"] = source_timestamp

    document = client.post("/api/v1/documents", json=doc_payload).json()
    client.post(f"/api/v1/documents/{document['id']}/chunks", json={"chunk_size": 200, "overlap": 0})
    client.post(f"/api/v1/documents/{document['id']}/embeddings")
    package = client.post(
        "/api/v1/context-packages",
        json={"project_id": project["id"], "query": query, "limit": 5},
    ).json()
    return {"project": project, "source": source, "document": document, "package": package}


def test_evaluate_fresh_and_boundary_items() -> None:
    package = SimpleNamespace(id="pkg-1", project_id="proj-1")
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    # Exactly at max_age_hours boundary (24h old) -> fresh
    boundary_item = SimpleNamespace(
        id="item-1",
        package_id="pkg-1",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="Fresh content",
        source_uri="./data/fresh.txt",
        source_timestamp=as_of - timedelta(hours=24),
        rank=1,
    )
    result = evaluate_context_package(package, [boundary_item], as_of=as_of, max_age_hours=24)
    assert result.status == "passed"
    assert result.items_checked == 1
    assert result.issues == []
    assert result.summary == {"issues": 0, "errors": 0, "warnings": 0}


def test_evaluate_stale_missing_timestamp_missing_uri_missing_provenance() -> None:
    package = SimpleNamespace(id="pkg-1", project_id="proj-1")
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)

    stale_item = SimpleNamespace(
        id="item-stale",
        package_id="pkg-1",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="Old policy",
        source_uri="./data/old.txt",
        source_timestamp=datetime(2026, 10, 1, 10, 0, 0),  # naive datetime from SQLite
        rank=1,
    )
    missing_ts_item = SimpleNamespace(
        id="item-no-ts",
        package_id="pkg-1",
        project_id="proj-1",
        chunk_id="chunk-2",
        document_id="doc-2",
        document_version_id="ver-2",
        source_id="src-2",
        content="Undated policy",
        source_uri="./data/undated.txt",
        source_timestamp=None,
        rank=2,
    )
    missing_uri_item = SimpleNamespace(
        id="item-no-uri",
        package_id="pkg-1",
        project_id="proj-1",
        chunk_id="chunk-3",
        document_id="doc-3",
        document_version_id="ver-3",
        source_id="src-3",
        content="No URI policy",
        source_uri="   ",
        source_timestamp=as_of - timedelta(hours=2),
        rank=3,
    )
    missing_prov_item = SimpleNamespace(
        id="item-no-prov",
        package_id="pkg-1",
        project_id="proj-other",
        chunk_id="",
        document_id="doc-4",
        document_version_id="",
        source_id="src-4",
        content="Broken provenance",
        source_uri="./data/broken.txt",
        source_timestamp=as_of - timedelta(hours=1),
        rank=4,
    )

    result = evaluate_context_package(
        package,
        [stale_item, missing_ts_item, missing_uri_item, missing_prov_item],
        as_of=as_of,
        max_age_hours=24,
    )
    assert result.status == "issues_found"
    assert result.items_checked == 4
    rules = {issue.rule for issue in result.issues}
    assert rules == {
        "stale_source_timestamp",
        "missing_source_timestamp",
        "missing_source_uri",
        "missing_provenance",
        "project_mismatch",
    }
    assert result.summary["errors"] == 2
    assert result.summary["warnings"] == 3
    assert result.summary["issues"] == 5


def test_validate_fresh_package_persists_run_and_retrieves_it(client: TestClient) -> None:
    created = _make_package_with_items(
        client,
        project_name="Validation Fresh Project",
        source_name="fresh-source",
        source_timestamp="2026-10-15T10:00:00Z",
    )
    package_id = created["package"]["id"]
    project_id = created["project"]["id"]

    response = client.post(
        f"/api/v1/context-packages/{package_id}/validate",
        json={"as_of": "2026-10-16T10:00:00Z", "max_age_hours": 48},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["package_id"] == package_id
    assert payload["project_id"] == project_id
    assert payload["status"] == "passed"
    assert payload["items_checked"] >= 1
    assert payload["max_age_hours"] == 48
    assert payload["summary"] == {"issues": 0, "errors": 0, "warnings": 0}
    assert payload["issues"] == []

    get_run = client.get(f"/api/v1/validation-runs/{payload['id']}")
    assert get_run.status_code == 200
    assert get_run.json()["id"] == payload["id"]

    list_runs = client.get(f"/api/v1/context-packages/{package_id}/validation-runs")
    assert list_runs.status_code == 200
    assert [entry["id"] for entry in list_runs.json()] == [payload["id"]]


def test_validate_stale_item_preserves_provenance_evidence(client: TestClient) -> None:
    created = _make_package_with_items(
        client,
        project_name="Validation Stale Project",
        source_name="stale-source",
        location="./data/stale-policy.txt",
        source_timestamp="2026-10-01T10:00:00Z",
    )
    package = created["package"]
    item = package["items"][0]

    response = client.post(
        f"/api/v1/context-packages/{package['id']}/validate",
        json={"as_of": "2026-10-20T10:00:00Z", "max_age_hours": 24},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    assert payload["summary"] == {"issues": 1, "errors": 0, "warnings": 1}

    issue = payload["issues"][0]
    assert issue["category"] == "freshness"
    assert issue["severity"] == "warning"
    assert issue["rule"] == "stale_source_timestamp"
    assert issue["remediation"]
    evidence = issue["evidence"][0]
    assert evidence["context_item_id"] == item["id"]
    assert evidence["chunk_id"] == item["chunk_id"]
    assert evidence["document_id"] == item["document_id"]
    assert evidence["document_version_id"] == item["document_version_id"]
    assert evidence["source_id"] == item["source_id"]
    assert evidence["source_uri"] == "./data/stale-policy.txt"
    assert evidence["source_timestamp"].startswith("2026-10-01T10:00:00")


def test_validate_missing_timestamp_and_missing_source_uri(client: TestClient) -> None:
    created = _make_package_with_items(
        client,
        project_name="Validation Missing Meta Project",
        source_name="missing-meta-source",
        location=None,
        source_uri=None,
        source_timestamp=None,
    )
    package_id = created["package"]["id"]

    response = client.post(f"/api/v1/context-packages/{package_id}/validate")
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    rules = {issue["rule"] for issue in payload["issues"]}
    assert "missing_source_timestamp" in rules
    assert "missing_source_uri" in rules
    assert payload["summary"]["issues"] == 2
    assert payload["summary"]["warnings"] == 2


def test_validate_missing_provenance_on_persisted_item(
    client: TestClient,
    db_session_factory,
) -> None:
    created = _make_package_with_items(
        client,
        project_name="Validation Missing Provenance Project",
        source_name="prov-source",
        source_timestamp="2026-10-15T10:00:00Z",
    )
    package_id = created["package"]["id"]
    project_id = created["project"]["id"]
    base_item = created["package"]["items"][0]

    with db_session_factory() as db:
        corrupted_item = ContextItem(
            package_id=package_id,
            chunk_id="",
            project_id=project_id,
            document_id=base_item["document_id"],
            document_version_id="",
            source_id=base_item["source_id"],
            content="Orphaned snapshot content",
            source_uri="./data/orphan.txt",
            source_timestamp=datetime(2026, 10, 15, 10, 0, 0, tzinfo=timezone.utc),
            relevance_score=0.5,
            rank=2,
        )
        db.add(corrupted_item)
        db.commit()

    response = client.post(
        f"/api/v1/context-packages/{package_id}/validate",
        json={"as_of": "2026-10-16T10:00:00Z", "max_age_hours": 48},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    assert payload["summary"]["errors"] == 1
    prov_issues = [issue for issue in payload["issues"] if issue["rule"] == "missing_provenance"]
    assert len(prov_issues) == 1
    assert prov_issues[0]["severity"] == "error"
    assert set(prov_issues[0]["evidence"][0]["missing_fields"]) == {"chunk_id", "document_version_id"}


def test_validate_empty_package(client: TestClient) -> None:
    project = client.post("/api/v1/projects", json={"name": "Empty Package Project"}).json()
    package = client.post(
        "/api/v1/context-packages",
        json={"project_id": project["id"], "query": "no matching chunks", "limit": 5},
    ).json()
    assert package["items"] == []

    response = client.post(f"/api/v1/context-packages/{package['id']}/validate")
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    assert payload["items_checked"] == 0
    assert payload["summary"] == {"issues": 1, "errors": 0, "warnings": 1}
    assert payload["issues"][0]["rule"] == "empty_package"
    assert payload["issues"][0]["category"] == "completeness"


def test_validate_nonexistent_package_and_run_return_404(client: TestClient) -> None:
    assert client.post("/api/v1/context-packages/does-not-exist/validate").status_code == 404
    assert client.get("/api/v1/context-packages/does-not-exist/validation-runs").status_code == 404
    assert client.get("/api/v1/validation-runs/does-not-exist").status_code == 404


def test_validation_project_isolation(client: TestClient) -> None:
    project_a_data = _make_package_with_items(
        client,
        project_name="Isolation Project A",
        source_name="source-a",
        source_timestamp="2026-10-15T10:00:00Z",
    )
    project_b_data = _make_package_with_items(
        client,
        project_name="Isolation Project B",
        source_name="source-b",
        source_timestamp="2026-10-15T10:00:00Z",
    )

    package_a_id = project_a_data["package"]["id"]
    package_b_id = project_b_data["package"]["id"]
    project_a_id = project_a_data["project"]["id"]
    project_b_id = project_b_data["project"]["id"]

    # Cross-project validation request is rejected as not found
    cross_validate = client.post(
        f"/api/v1/context-packages/{package_a_id}/validate",
        json={"project_id": project_b_id},
    )
    assert cross_validate.status_code == 404

    run_a = client.post(
        f"/api/v1/context-packages/{package_a_id}/validate",
        json={"project_id": project_a_id, "as_of": "2026-10-16T10:00:00Z", "max_age_hours": 48},
    )
    assert run_a.status_code == 201
    run_a_id = run_a.json()["id"]

    # Scoped GET endpoints enforce project boundary
    assert client.get(f"/api/v1/validation-runs/{run_a_id}", params={"project_id": project_b_id}).status_code == 404
    assert (
        client.get(
            f"/api/v1/context-packages/{package_a_id}/validation-runs",
            params={"project_id": project_b_id},
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/validation-runs/{run_a_id}", params={"project_id": project_a_id}).status_code == 200
    assert client.get(f"/api/v1/context-packages/{package_b_id}/validation-runs").json() == []


def test_validation_consumes_immutable_snapshot_not_mutable_document(
    client: TestClient,
    db_session_factory,
) -> None:
    created = _make_package_with_items(
        client,
        project_name="Snapshot Immutability Project",
        source_name="immutable-source",
        location="./data/original.txt",
        source_timestamp="2026-10-01T10:00:00Z",
    )
    document_id = created["document"]["id"]
    package_id = created["package"]["id"]

    # Mutate underlying Document after ContextPackage snapshot was saved
    with db_session_factory() as db:
        doc = db.query(Document).filter(Document.id == document_id).first()
        assert doc is not None
        doc.source_uri = "./data/mutated.txt"
        doc.source_timestamp = datetime(2026, 10, 20, 9, 0, 0, tzinfo=timezone.utc)
        db.commit()

    response = client.post(
        f"/api/v1/context-packages/{package_id}/validate",
        json={"as_of": "2026-10-20T10:00:00Z", "max_age_hours": 24},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    assert payload["issues"][0]["rule"] == "stale_source_timestamp"
    assert payload["issues"][0]["evidence"][0]["source_uri"] == "./data/original.txt"
    assert payload["issues"][0]["evidence"][0]["source_timestamp"].startswith("2026-10-01T10:00:00")


def test_validation_run_persistence_is_atomic_on_failure(
    client: TestClient,
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = _make_package_with_items(
        client,
        project_name="Atomic Validation Project",
        source_name="atomic-source",
        source_timestamp="2026-10-01T10:00:00Z",
    )
    package_id = created["package"]["id"]

    from app.services import validation as validation_service

    def boom(*args, **kwargs):
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(validation_service, "_build_issue_record", boom)
    with pytest.raises(RuntimeError, match="Simulated persistence failure"):
        client.post(
            f"/api/v1/context-packages/{package_id}/validate",
            json={"as_of": "2026-10-20T10:00:00Z", "max_age_hours": 24},
        )

    with db_session_factory() as db:
        assert db.query(ValidationRun).filter(ValidationRun.package_id == package_id).count() == 0
