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


def test_evaluate_exact_duplicate_near_duplicate_and_low_relevance() -> None:
    package = SimpleNamespace(id="pkg-dup", project_id="proj-1")
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=2)

    item_1 = SimpleNamespace(
        id="item-1",
        package_id="pkg-dup",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="Active customers receive priority billing support during business hours.",
        source_uri="./data/doc1.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.9,
        rank=1,
    )
    # Exact duplicate of item_1 (different line ending / trailing whitespace -> same canonical hash)
    item_2 = SimpleNamespace(
        id="item-2",
        package_id="pkg-dup",
        project_id="proj-1",
        chunk_id="chunk-2",
        document_id="doc-2",
        document_version_id="ver-2",
        source_id="src-2",
        content="Active customers receive priority billing support during business hours.\r\n",
        source_uri="./data/doc2.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.85,
        rank=2,
    )
    # Near duplicate of item_1/item_2 (one word changed, different canonical hash)
    item_3 = SimpleNamespace(
        id="item-3",
        package_id="pkg-dup",
        project_id="proj-1",
        chunk_id="chunk-3",
        document_id="doc-3",
        document_version_id="ver-3",
        source_id="src-3",
        content="Active customers receive priority billing support during extended hours.",
        source_uri="./data/doc3.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.7,
        rank=3,
    )
    # Distinct content, but low relevance score
    item_4 = SimpleNamespace(
        id="item-4",
        package_id="pkg-dup",
        project_id="proj-1",
        chunk_id="chunk-4",
        document_id="doc-4",
        document_version_id="ver-4",
        source_id="src-4",
        content="Warehouse inventory audits occur quarterly across regional distribution hubs.",
        source_uri="./data/doc4.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.12,
        rank=4,
    )

    result = evaluate_context_package(
        package,
        [item_1, item_2, item_3, item_4],
        as_of=as_of,
        max_age_hours=24,
        min_relevance_score=0.25,
        near_duplicate_threshold=0.8,
    )

    assert result.status == "issues_found"
    rules = [issue.rule for issue in result.issues]
    assert "exact_duplicate_content" in rules
    assert "near_duplicate_content" in rules
    assert "low_relevance_score" in rules

    exact_issues = [issue for issue in result.issues if issue.rule == "exact_duplicate_content"]
    assert len(exact_issues) == 1
    assert exact_issues[0].category == "duplication"
    assert exact_issues[0].severity == "warning"
    assert [entry["context_item_id"] for entry in exact_issues[0].evidence] == ["item-1", "item-2"]

    near_issues = [issue for issue in result.issues if issue.rule == "near_duplicate_content"]
    assert len(near_issues) >= 1
    assert near_issues[0].category == "duplication"
    assert near_issues[0].severity == "warning"
    # Exact duplicate pair (item-1, item-2) must not be emitted as near-duplicate
    near_pairs = {
        tuple(entry["context_item_id"] for entry in issue.evidence)
        for issue in near_issues
    }
    assert ("item-1", "item-2") not in near_pairs

    rel_issues = [issue for issue in result.issues if issue.rule == "low_relevance_score"]
    assert len(rel_issues) == 1
    assert rel_issues[0].category == "relevance"
    assert rel_issues[0].severity == "warning"
    assert rel_issues[0].context_item_id == "item-4"
    assert rel_issues[0].evidence[0]["relevance_score"] == 0.12
    assert rel_issues[0].evidence[0]["min_relevance_score"] == 0.25


def test_evaluate_distinct_overlapping_chunks_below_threshold_pass() -> None:
    package = SimpleNamespace(id="pkg-ok", project_id="proj-1")
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=1)

    chunk_0 = SimpleNamespace(
        id="item-0",
        package_id="pkg-ok",
        project_id="proj-1",
        chunk_id="chunk-0",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="Section one covers account onboarding steps and initial verification checks for new users.",
        source_uri="./data/guide.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.75,
        rank=1,
    )
    chunk_1 = SimpleNamespace(
        id="item-1",
        package_id="pkg-ok",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="New users then configure billing alerts, webhook retries, and retention policies.",
        source_uri="./data/guide.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.65,
        rank=2,
    )

    result = evaluate_context_package(
        package,
        [chunk_0, chunk_1],
        as_of=as_of,
        max_age_hours=24,
        min_relevance_score=0.2,
        near_duplicate_threshold=0.8,
    )
    assert result.status == "passed"
    assert result.issues == []


def test_validate_api_detects_duplicates_and_low_relevance_via_request_policy(
    client: TestClient,
    db_session_factory,
) -> None:
    created = _make_package_with_items(
        client,
        project_name="Slice 2 API Project",
        source_name="policy-a",
        location="./data/policy-a.txt",
        source_timestamp="2026-10-15T10:00:00Z",
        content="Active customers receive priority support and dedicated incident response.",
        query="active customer priority support",
    )
    package_id = created["package"]["id"]
    project_id = created["project"]["id"]
    base_item = created["package"]["items"][0]

    # Add an exact duplicate snapshot item and a low-relevance distinct snapshot item
    with db_session_factory() as db:
        db.add(
            ContextItem(
                package_id=package_id,
                chunk_id=base_item["chunk_id"],
                project_id=project_id,
                document_id=base_item["document_id"],
                document_version_id=base_item["document_version_id"],
                source_id=base_item["source_id"],
                content=base_item["content"],
                source_uri=base_item["source_uri"],
                source_timestamp=datetime(2026, 10, 15, 10, 0, 0, tzinfo=timezone.utc),
                relevance_score=0.5,
                rank=2,
            )
        )
        db.add(
            ContextItem(
                package_id=package_id,
                chunk_id=base_item["chunk_id"],
                project_id=project_id,
                document_id=base_item["document_id"],
                document_version_id=base_item["document_version_id"],
                source_id=base_item["source_id"],
                content="Unrelated office parking permit schedule for campus visitors.",
                source_uri=base_item["source_uri"],
                source_timestamp=datetime(2026, 10, 15, 10, 0, 0, tzinfo=timezone.utc),
                relevance_score=0.15,
                rank=3,
            )
        )
        db.commit()

    response = client.post(
        f"/api/v1/context-packages/{package_id}/validate",
        json={
            "as_of": "2026-10-16T10:00:00Z",
            "max_age_hours": 48,
            "min_relevance_score": 0.3,
            "near_duplicate_threshold": 0.85,
        },
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    rules = {issue["rule"] for issue in payload["issues"]}
    assert "exact_duplicate_content" in rules
    assert "low_relevance_score" in rules
    assert payload["metadata"]["min_relevance_score"] == 0.3
    assert payload["metadata"]["near_duplicate_threshold"] == 0.85


def test_evaluate_structured_json_contradiction_and_distinct_subjects() -> None:
    package = SimpleNamespace(
        id="pkg-contra",
        project_id="proj-1",
        query="customer status tier",
    )
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    ts_old = as_of - timedelta(hours=10)
    ts_new = as_of - timedelta(hours=2)

    item_1 = SimpleNamespace(
        id="item-1",
        package_id="pkg-contra",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content='{"customer_id":"C-101","status":"active","tier":"gold"}',
        source_uri="./data/crm-oct10.json",
        source_timestamp=ts_old,
        relevance_score=0.9,
        rank=1,
    )
    item_2 = SimpleNamespace(
        id="item-2",
        package_id="pkg-contra",
        project_id="proj-1",
        chunk_id="chunk-2",
        document_id="doc-2",
        document_version_id="ver-2",
        source_id="src-2",
        content='{"customer_id":"C-101","status":"cancelled","tier":"gold"}',
        source_uri="./data/crm-oct20.json",
        source_timestamp=ts_new,
        relevance_score=0.88,
        rank=2,
    )
    # Different customer_id -> must NOT conflict with C-101
    item_3 = SimpleNamespace(
        id="item-3",
        package_id="pkg-contra",
        project_id="proj-1",
        chunk_id="chunk-3",
        document_id="doc-3",
        document_version_id="ver-3",
        source_id="src-3",
        content='{"customer_id":"C-202","status":"suspended","tier":"silver"}',
        source_uri="./data/crm-c202.json",
        source_timestamp=ts_new,
        relevance_score=0.75,
        rank=3,
    )

    result = evaluate_context_package(
        package,
        [item_1, item_2, item_3],
        as_of=as_of,
        max_age_hours=24,
        min_query_coverage=0.5,
    )

    contradictions = [i for i in result.issues if i.rule == "structured_claim_contradiction"]
    assert len(contradictions) == 1
    issue = contradictions[0]
    assert issue.category == "contradiction"
    assert issue.severity == "error"
    assert len(issue.evidence) == 2
    assert issue.evidence[0]["subject"] == "customer_id=C-101"
    assert issue.evidence[0]["field"] == "status"
    assert {entry["claim_value"] for entry in issue.evidence} == {"active", "cancelled"}
    assert {entry["document_id"] for entry in issue.evidence} == {"doc-1", "doc-2"}


def test_evaluate_structured_kv_contradiction_ignores_free_text() -> None:
    package = SimpleNamespace(
        id="pkg-kv",
        project_id="proj-1",
        query="refund window policy",
    )
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=1)

    kv_1 = SimpleNamespace(
        id="item-kv-1",
        package_id="pkg-kv",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="policy_id: refund-standard\nrefund_window_days: 5\nsupport_tier: priority",
        source_uri="./data/policy-v1.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.9,
        rank=1,
    )
    kv_2 = SimpleNamespace(
        id="item-kv-2",
        package_id="pkg-kv",
        project_id="proj-1",
        chunk_id="chunk-2",
        document_id="doc-2",
        document_version_id="ver-2",
        source_id="src-2",
        content="policy_id: refund-standard\nrefund_window_days: 14\nsupport_tier: priority",
        source_uri="./data/policy-v2.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.85,
        rank=2,
    )
    # Arbitrary free text must NOT be parsed as structured contradictions
    prose_1 = SimpleNamespace(
        id="item-prose-1",
        package_id="pkg-kv",
        project_id="proj-1",
        chunk_id="chunk-3",
        document_id="doc-3",
        document_version_id="ver-3",
        source_id="src-3",
        content="Note: Active customers receive priority support and refunds are handled quickly.",
        source_uri="./data/notes-1.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.7,
        rank=3,
    )
    prose_2 = SimpleNamespace(
        id="item-prose-2",
        package_id="pkg-kv",
        project_id="proj-1",
        chunk_id="chunk-4",
        document_id="doc-4",
        document_version_id="ver-4",
        source_id="src-4",
        content="Note: Standard customers wait for manual escalation during peak periods.",
        source_uri="./data/notes-2.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.65,
        rank=4,
    )

    result = evaluate_context_package(
        package,
        [kv_1, kv_2, prose_1, prose_2],
        as_of=as_of,
        max_age_hours=24,
        min_query_coverage=0.5,
    )
    contradictions = [i for i in result.issues if i.rule == "structured_claim_contradiction"]
    assert len(contradictions) == 1
    assert contradictions[0].evidence[0]["field"] == "refund_window_days"
    assert {entry["claim_value"] for entry in contradictions[0].evidence} == {"5", "14"}


def test_evaluate_evidence_coverage_metrics_and_low_coverage_warning() -> None:
    package = SimpleNamespace(
        id="pkg-cov",
        project_id="proj-1",
        query="refund policy sla escalation",
    )
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=1)

    item = SimpleNamespace(
        id="item-cov-1",
        package_id="pkg-cov",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content="Our refund policy guarantees processing within five business days.",
        source_uri="./data/refund.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.8,
        rank=1,
    )

    result = evaluate_context_package(
        package,
        [item],
        as_of=as_of,
        max_age_hours=24,
        min_query_coverage=0.75,
    )
    assert result.coverage["item_count"] == 1
    assert result.coverage["unique_documents"] == 1
    assert result.coverage["unique_sources"] == 1
    assert result.coverage["query_terms_total"] == 4
    assert result.coverage["query_terms_covered"] == 2
    assert result.coverage["missing_query_terms"] == ["escalation", "sla"]
    assert result.coverage["query_term_coverage"] == 0.5
    assert result.coverage["definitions"]
    assert result.coverage["limits"]

    cov_issues = [i for i in result.issues if i.rule == "insufficient_query_term_coverage"]
    assert len(cov_issues) == 1
    assert cov_issues[0].category == "coverage"
    assert cov_issues[0].severity == "warning"


def test_validate_api_detects_structured_contradiction_and_returns_coverage(
    client: TestClient,
) -> None:
    project = client.post("/api/v1/projects", json={"name": "Slice 3 Contradiction Project"}).json()
    src_a = client.post(
        "/api/v1/sources",
        json={"project_id": project["id"], "name": "crm-a", "source_type": "json", "location": "./crm-a.json"},
    ).json()
    src_b = client.post(
        "/api/v1/sources",
        json={"project_id": project["id"], "name": "crm-b", "source_type": "json", "location": "./crm-b.json"},
    ).json()

    doc_a = client.post(
        "/api/v1/documents",
        json={
            "project_id": project["id"],
            "source_id": src_a["id"],
            "title": "Customer Record A",
            "content_type": "json",
            "content": '{"customer_id": "C-101", "status": "active"}',
            "source_timestamp": "2026-10-10T10:00:00Z",
        },
    ).json()
    doc_b = client.post(
        "/api/v1/documents",
        json={
            "project_id": project["id"],
            "source_id": src_b["id"],
            "title": "Customer Record B",
            "content_type": "json",
            "content": '{"customer_id": "C-101", "status": "cancelled"}',
            "source_timestamp": "2026-10-15T10:00:00Z",
        },
    ).json()

    for doc_id in (doc_a["id"], doc_b["id"]):
        client.post(f"/api/v1/documents/{doc_id}/chunks", json={"chunk_size": 500, "overlap": 0})
        client.post(f"/api/v1/documents/{doc_id}/embeddings")

    package = client.post(
        "/api/v1/context-packages",
        json={"project_id": project["id"], "query": "C-101 status", "limit": 5},
    ).json()

    response = client.post(
        f"/api/v1/context-packages/{package['id']}/validate",
        json={"as_of": "2026-10-16T10:00:00Z", "max_age_hours": 240, "min_query_coverage": 0.5},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "issues_found"
    assert payload["coverage"]["unique_documents"] == 2
    assert payload["coverage"]["unique_sources"] == 2
    assert payload["coverage"]["query_term_coverage"] > 0.0
    assert payload["metadata"]["min_query_coverage"] == 0.5

    contradictions = [i for i in payload["issues"] if i["rule"] == "structured_claim_contradiction"]
    assert len(contradictions) == 1
    assert contradictions[0]["severity"] == "error"
    assert {e["claim_value"] for e in contradictions[0]["evidence"]} == {"active", "cancelled"}


def test_untrusted_json_nan_and_oversized_text_are_handled_safely() -> None:
    package = SimpleNamespace(
        id="pkg-sec",
        project_id="proj-1",
        query="policy status",
    )
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=1)

    # Non-finite floats in JSON must not raise or become structured claims
    nan_item_1 = SimpleNamespace(
        id="item-nan-1",
        package_id="pkg-sec",
        project_id="proj-1",
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        source_id="src-1",
        content='{"policy_id":"p1","limit":NaN}',
        source_uri="./data/nan1.json",
        source_timestamp=fresh_ts,
        relevance_score=0.8,
        rank=1,
    )
    nan_item_2 = SimpleNamespace(
        id="item-nan-2",
        package_id="pkg-sec",
        project_id="proj-1",
        chunk_id="chunk-2",
        document_id="doc-2",
        document_version_id="ver-2",
        source_id="src-2",
        content='{"policy_id":"p1","limit":Infinity}',
        source_uri="./data/nan2.json",
        source_timestamp=fresh_ts,
        relevance_score=0.8,
        rank=2,
    )
    # Oversized near-identical items (>4000 chars) still trigger token-based near-duplicate safely
    large_prefix = " ".join(f"policy_clause_{i}" for i in range(400)) + " "
    big_item_1 = SimpleNamespace(
        id="item-big-1",
        package_id="pkg-sec",
        project_id="proj-1",
        chunk_id="chunk-3",
        document_id="doc-3",
        document_version_id="ver-3",
        source_id="src-3",
        content=large_prefix + "alpha",
        source_uri="./data/big1.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.8,
        rank=3,
    )
    big_item_2 = SimpleNamespace(
        id="item-big-2",
        package_id="pkg-sec",
        project_id="proj-1",
        chunk_id="chunk-4",
        document_id="doc-4",
        document_version_id="ver-4",
        source_id="src-4",
        content=large_prefix + "beta",
        source_uri="./data/big2.txt",
        source_timestamp=fresh_ts,
        relevance_score=0.8,
        rank=4,
    )

    result = evaluate_context_package(
        package,
        [nan_item_1, nan_item_2, big_item_1, big_item_2],
        as_of=as_of,
        max_age_hours=24,
        min_query_coverage=0.5,
    )
    rules = {issue.rule for issue in result.issues}
    assert "structured_claim_contradiction" not in rules
    near_dups = [issue for issue in result.issues if issue.rule == "near_duplicate_content"]
    big_near_dups = [issue for issue in near_dups if issue.context_item_id == "item-big-1"]
    assert len(big_near_dups) == 1
    assert big_near_dups[0].evidence[1]["sequence_similarity"] is None


def test_validate_rejects_invalid_policy_bounds_with_422(client: TestClient) -> None:
    created = _make_package_with_items(
        client,
        project_name="Validation 422 Bounds Project",
        source_name="bounds-source",
    )
    package_id = created["package"]["id"]

    for bad_payload in (
        {"max_age_hours": 0},
        {"min_relevance_score": 1.5},
        {"near_duplicate_threshold": 0.0},
        {"min_query_coverage": -0.1},
    ):
        response = client.post(f"/api/v1/context-packages/{package_id}/validate", json=bad_payload)
        assert response.status_code == 422


def test_validate_synthetic_multi_issue_dataset_end_to_end(client: TestClient) -> None:
    project = client.post("/api/v1/projects", json={"name": "Synthetic Multi-Issue Project"}).json()
    src_dated = client.post(
        "/api/v1/sources",
        json={"project_id": project["id"], "name": "crm-dated", "source_type": "json", "location": "./crm.json"},
    ).json()
    src_undated = client.post(
        "/api/v1/sources",
        json={"project_id": project["id"], "name": "notes-undated", "source_type": "text"},
    ).json()

    docs = [
        # Stale + conflicting status="active"
        {
            "project_id": project["id"],
            "source_id": src_dated["id"],
            "title": "CRM Snapshot Old",
            "content_type": "json",
            "content": '{"customer_id": "C-900", "status": "active", "tier": "gold"}',
            "source_timestamp": "2026-10-01T10:00:00Z",
        },
        # Fresh + conflicting status="cancelled"
        {
            "project_id": project["id"],
            "source_id": src_dated["id"],
            "title": "CRM Snapshot New",
            "content_type": "json",
            "content": '{"customer_id": "C-900", "status": "cancelled", "tier": "gold"}',
            "source_timestamp": "2026-10-19T10:00:00Z",
        },
        # Duplicate of CRM Snapshot New
        {
            "project_id": project["id"],
            "source_id": src_dated["id"],
            "title": "CRM Snapshot New Copy",
            "content_type": "json",
            "content": '{"customer_id": "C-900", "status": "cancelled", "tier": "gold"}',
            "source_timestamp": "2026-10-19T10:00:00Z",
        },
        # Missing source_uri and missing source_timestamp
        {
            "project_id": project["id"],
            "source_id": src_undated["id"],
            "title": "Undated Escalation Note",
            "content_type": "text",
            "content": "Customer C-900 escalation requires billing review.",
        },
    ]

    for doc_payload in docs:
        doc = client.post("/api/v1/documents", json=doc_payload).json()
        client.post(f"/api/v1/documents/{doc['id']}/chunks", json={"chunk_size": 500, "overlap": 0})
        client.post(f"/api/v1/documents/{doc['id']}/embeddings")

    package = client.post(
        "/api/v1/context-packages",
        json={"project_id": project["id"], "query": "C-900 status sla", "limit": 10},
    ).json()

    validate_res = client.post(
        f"/api/v1/context-packages/{package['id']}/validate",
        json={
            "project_id": project["id"],
            "as_of": "2026-10-20T10:00:00Z",
            "max_age_hours": 72,
            "min_relevance_score": 0.4,
            "min_query_coverage": 0.9,
        },
    )
    assert validate_res.status_code == 201
    report = validate_res.json()
    assert report["status"] == "issues_found"
    assert report["items_checked"] == 4
    rules = {issue["rule"] for issue in report["issues"]}
    assert {
        "stale_source_timestamp",
        "missing_source_timestamp",
        "missing_source_uri",
        "exact_duplicate_content",
        "structured_claim_contradiction",
        "insufficient_query_term_coverage",
    } <= rules
    assert report["summary"]["issues"] == len(report["issues"])
    assert report["summary"]["errors"] >= 1
    assert report["coverage"]["missing_query_terms"] == ["sla"]

    reloaded = client.get(
        f"/api/v1/validation-runs/{report['id']}",
        params={"project_id": project["id"]},
    )
    assert reloaded.status_code == 200
    assert reloaded.json()["id"] == report["id"]
    assert len(reloaded.json()["issues"]) == len(report["issues"])



def _kv_item(item_id: str, document_id: str, version_id: str, content: str, rank: int, ts: datetime):
    return SimpleNamespace(
        id=item_id,
        package_id="pkg-subject",
        project_id="proj-1",
        chunk_id=f"chunk-{item_id}",
        document_id=document_id,
        document_version_id=version_id,
        source_id=f"src-{document_id}",
        content=content,
        source_uri=f"./data/{document_id}.txt",
        source_timestamp=ts,
        relevance_score=0.9,
        rank=rank,
    )


def test_claims_without_identifier_do_not_conflict_across_documents() -> None:
    package = SimpleNamespace(id="pkg-subject", project_id="proj-1", query="ticket status")
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=1)

    # Two unrelated tickets with no identifier field, in separate documents.
    ticket_a = _kv_item("item-a", "doc-a", "ver-a", "status: open\npriority: high", 1, fresh_ts)
    ticket_b = _kv_item("item-b", "doc-b", "ver-b", "status: closed\npriority: low", 2, fresh_ts)
    json_a = _kv_item("item-c", "doc-c", "ver-c", '{"status":"open","owner":"ana"}', 3, fresh_ts)
    json_b = _kv_item("item-d", "doc-d", "ver-d", '{"status":"closed","owner":"ben"}', 4, fresh_ts)

    result = evaluate_context_package(
        package,
        [ticket_a, ticket_b, json_a, json_b],
        as_of=as_of,
        max_age_hours=24,
    )

    contradictions = [i for i in result.issues if i.rule == "structured_claim_contradiction"]
    assert contradictions == []


def test_claims_without_identifier_still_conflict_within_one_document() -> None:
    package = SimpleNamespace(id="pkg-subject", project_id="proj-1", query="ticket status")
    as_of = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    fresh_ts = as_of - timedelta(hours=1)

    # Two versions of the same document disagree on the same field.
    version_1 = _kv_item("item-v1", "doc-a", "ver-1", "status: open\npriority: high", 1, fresh_ts)
    version_2 = _kv_item("item-v2", "doc-a", "ver-2", "status: closed\npriority: high", 2, fresh_ts)

    result = evaluate_context_package(
        package,
        [version_1, version_2],
        as_of=as_of,
        max_age_hours=24,
    )

    contradictions = [i for i in result.issues if i.rule == "structured_claim_contradiction"]
    assert len(contradictions) == 1
    issue = contradictions[0]
    assert issue.evidence[0]["field"] == "status"
    assert {entry["subject"] for entry in issue.evidence} == {"document=doc-a"}
    assert {entry["claim_value"] for entry in issue.evidence} == {"open", "closed"}


def test_validation_issues_reload_in_evaluation_order(db_session_factory) -> None:
    from app.models.validation import ValidationIssue

    session = db_session_factory()
    run = ValidationRun(
        id="run-order",
        project_id="proj-1",
        package_id="pkg-1",
        status="issues_found",
        as_of=datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc),
        max_age_hours=24,
        items_checked=3,
        summary_json={"issues": 3, "errors": 0, "warnings": 3},
    )
    session.add(run)
    created_at = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)
    # Insert out of order with identical timestamps, as happens within one transaction.
    for position, rule in ((2, "third"), (0, "first"), (1, "second")):
        session.add(
            ValidationIssue(
                id=f"issue-{rule}",
                run_id="run-order",
                project_id="proj-1",
                package_id="pkg-1",
                category="freshness",
                severity="warning",
                rule=rule,
                position=position,
                message=rule,
                evidence=[],
                remediation="none",
                created_at=created_at,
            )
        )
    session.commit()
    session.close()

    fresh_session = db_session_factory()
    reloaded = fresh_session.get(ValidationRun, "run-order")
    assert [issue.rule for issue in reloaded.issues] == ["first", "second", "third"]
    assert [issue.position for issue in reloaded.issues] == [0, 1, 2]
    fresh_session.close()


def test_validate_api_returns_issue_positions_in_order(client: TestClient) -> None:
    created = _make_package_with_items(
        client,
        project_name="Issue Order Project",
        source_name="order-source",
        location=None,
        source_uri=None,
        source_timestamp=None,
    )
    package_id = created["package"]["id"]

    response = client.post(f"/api/v1/context-packages/{package_id}/validate", json={})
    assert response.status_code == 201
    payload = response.json()
    assert len(payload["issues"]) >= 2
    assert [issue["position"] for issue in payload["issues"]] == list(range(len(payload["issues"])))

    reloaded = client.get(f"/api/v1/validation-runs/{payload['id']}").json()
    assert [issue["id"] for issue in reloaded["issues"]] == [issue["id"] for issue in payload["issues"]]
