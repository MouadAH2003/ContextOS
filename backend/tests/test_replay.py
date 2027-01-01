from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.services.embeddings import DeterministicProvider, get_embedding_provider
from app.services.replay import compare_context_packages


class AlternateProvider(DeterministicProvider):
    name = "alternate-local"
    semantic_weight = 0.6

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [vector[::-1] for vector in super().embed(texts)]


def _ingest_and_index(
    client: TestClient,
    project_id: str,
    source_id: str,
    title: str,
    content: str,
    source_timestamp: str | None = "2026-10-15T10:00:00Z",
) -> dict:
    payload: dict = {
        "project_id": project_id,
        "source_id": source_id,
        "title": title,
        "content_type": "text",
        "content": content,
    }
    if source_timestamp is not None:
        payload["source_timestamp"] = source_timestamp
    doc = client.post("/api/v1/documents", json=payload).json()
    client.post(f"/api/v1/documents/{doc['id']}/chunks", json={"chunk_size": 500, "overlap": 0})
    client.post(f"/api/v1/documents/{doc['id']}/embeddings")
    return doc


def test_compare_context_packages_detects_added_removed_changed_and_unchanged() -> None:
    ts = datetime(2026, 10, 15, 10, 0, 0, tzinfo=timezone.utc)
    left_pkg = SimpleNamespace(
        id="pkg-left",
        project_id="proj-1",
        query="refund policy",
        limit_count=3,
        package_metadata={"provider": "deterministic-local", "semantic_weight": 0.25},
    )
    right_pkg = SimpleNamespace(
        id="pkg-right",
        project_id="proj-1",
        query="refund policy",
        limit_count=3,
        package_metadata={"provider": "fastembed:all-MiniLM-L6-v2", "semantic_weight": 0.7},
    )

    left_items = [
        SimpleNamespace(
            id="l-1",
            chunk_id="chunk-same",
            document_id="doc-1",
            document_version_id="ver-1",
            source_id="src-1",
            content="Refunds take five days.",
            source_uri="./refund.txt",
            source_timestamp=ts,
            rank=1,
            relevance_score=0.8,
            item_metadata={"lexical_score": 0.9, "semantic_score": 0.5},
        ),
        SimpleNamespace(
            id="l-2",
            chunk_id="chunk-moved",
            document_id="doc-2",
            document_version_id="ver-2",
            source_id="src-2",
            content="Priority support policy.",
            source_uri="./support.txt",
            source_timestamp=ts,
            rank=2,
            relevance_score=0.5,
            item_metadata={"lexical_score": 0.5, "semantic_score": 0.5},
        ),
        SimpleNamespace(
            id="l-3",
            chunk_id="chunk-gone",
            document_id="doc-3",
            document_version_id="ver-3",
            source_id="src-3",
            content="Old archived notice.",
            source_uri="./old.txt",
            source_timestamp=ts,
            rank=3,
            relevance_score=0.3,
            item_metadata={"lexical_score": 0.3, "semantic_score": 0.3},
        ),
    ]
    right_items = [
        SimpleNamespace(
            id="r-1",
            chunk_id="chunk-same",
            document_id="doc-1",
            document_version_id="ver-1",
            source_id="src-1",
            content="Refunds take five days.",
            source_uri="./refund.txt",
            source_timestamp=ts,
            rank=1,
            relevance_score=0.8,
            item_metadata={"lexical_score": 0.9, "semantic_score": 0.5},
        ),
        SimpleNamespace(
            id="r-2",
            chunk_id="chunk-moved",
            document_id="doc-2",
            document_version_id="ver-2",
            source_id="src-2",
            content="Priority support policy.",
            source_uri="./support.txt",
            source_timestamp=ts,
            rank=3,
            relevance_score=0.4,
            item_metadata={"lexical_score": 0.5, "semantic_score": 0.1667},
        ),
        SimpleNamespace(
            id="r-3",
            chunk_id="chunk-new",
            document_id="doc-4",
            document_version_id="ver-4",
            source_id="src-4",
            content="Updated refund escalation SLA.",
            source_uri="./sla.txt",
            source_timestamp=ts,
            rank=2,
            relevance_score=0.72,
            item_metadata={"lexical_score": 0.6, "semantic_score": 0.8},
        ),
    ]

    result = compare_context_packages(left_pkg, left_items, right_pkg, right_items)
    assert result["summary"]["unchanged_count"] == 1
    assert result["summary"]["changed_count"] == 1
    assert result["summary"]["added_count"] == 1
    assert result["summary"]["removed_count"] == 1
    assert result["metadata_delta"]["provider_changed"] is True
    assert result["metadata_delta"]["left_provider"] == "deterministic-local"
    assert result["metadata_delta"]["right_provider"] == "fastembed:all-MiniLM-L6-v2"

    changed = result["changed"][0]
    assert changed["chunk_id"] == "chunk-moved"
    assert changed["rank_delta"] == 1
    assert changed["relevance_delta"] == -0.1
    assert changed["left_rank"] == 2
    assert changed["right_rank"] == 3
    assert result["added"][0]["chunk_id"] == "chunk-new"
    assert result["removed"][0]["chunk_id"] == "chunk-gone"


def test_replay_context_package_creates_linked_snapshot_and_compares(client: TestClient) -> None:
    project = client.post("/api/v1/projects", json={"name": "Replay Demo Project"}).json()
    source = client.post(
        "/api/v1/sources",
        json={"project_id": project["id"], "name": "policies", "source_type": "text", "location": "./policies.txt"},
    ).json()

    _ingest_and_index(
        client,
        project["id"],
        source["id"],
        "Refund Policy",
        "Refund requests are processed within five business days.",
        source_timestamp="2026-10-01T10:00:00Z",
    )

    original = client.post(
        "/api/v1/context-packages",
        json={"project_id": project["id"], "query": "refund policy", "limit": 5},
    ).json()
    assert len(original["items"]) == 1

    # Add a new document matching the same query after the original snapshot was saved
    _ingest_and_index(
        client,
        project["id"],
        source["id"],
        "Refund Escalation Policy",
        "Refund policy escalations are reviewed by billing support within one day.",
        source_timestamp="2026-10-19T10:00:00Z",
    )

    # Validate both before/after so comparison includes validation delta
    val_left = client.post(
        f"/api/v1/context-packages/{original['id']}/validate",
        json={"project_id": project["id"], "as_of": "2026-10-20T10:00:00Z", "max_age_hours": 48},
    )
    assert val_left.status_code == 201

    replay_res = client.post(
        f"/api/v1/context-packages/{original['id']}/replay",
        json={"project_id": project["id"]},
    )
    assert replay_res.status_code == 201
    replayed = replay_res.json()
    assert replayed["id"] != original["id"]
    assert replayed["query"] == original["query"]
    assert replayed["limit_count"] == original["limit_count"]
    assert replayed["metadata"]["replayed_from_package_id"] == original["id"]
    assert len(replayed["items"]) == 2

    val_right = client.post(
        f"/api/v1/context-packages/{replayed['id']}/validate",
        json={"project_id": project["id"], "as_of": "2026-10-20T10:00:00Z", "max_age_hours": 48},
    )
    assert val_right.status_code == 201

    diff_res = client.get(
        "/api/v1/context-packages/compare",
        params={"left_id": original["id"], "right_id": replayed["id"], "project_id": project["id"]},
    )
    assert diff_res.status_code == 200
    diff = diff_res.json()
    assert diff["left_package_id"] == original["id"]
    assert diff["right_package_id"] == replayed["id"]
    assert diff["summary"]["added_count"] == 1
    assert diff["summary"]["removed_count"] == 0
    assert diff["validation_delta"] is not None
    assert diff["validation_delta"]["left_run_id"] == val_left.json()["id"]
    assert diff["validation_delta"]["right_run_id"] == val_right.json()["id"]
    assert diff["summary"]["issues_persisting"] >= 1


def test_replay_with_alternate_provider_records_provider_change(client: TestClient) -> None:
    project = client.post("/api/v1/projects", json={"name": "Replay Provider Switch"}).json()
    source = client.post(
        "/api/v1/sources",
        json={"project_id": project["id"], "name": "wiki", "source_type": "text"},
    ).json()
    _ingest_and_index(client, project["id"], source["id"], "Guide", "Active customers receive priority support.")

    original = client.post(
        "/api/v1/context-packages",
        json={"project_id": project["id"], "query": "active support", "limit": 3},
    ).json()

    app.dependency_overrides[get_embedding_provider] = lambda: AlternateProvider()
    try:
        replayed = client.post(f"/api/v1/context-packages/{original['id']}/replay").json()
    finally:
        app.dependency_overrides.pop(get_embedding_provider, None)

    assert replayed["metadata"]["replayed_from_package_id"] == original["id"]
    assert replayed["metadata"]["replayed_from_provider"] == "deterministic-local"
    assert replayed["metadata"]["provider"] == "alternate-local"

    diff = client.get(
        "/api/v1/context-packages/compare",
        params={"left_id": original["id"], "right_id": replayed["id"]},
    ).json()
    assert diff["metadata_delta"]["provider_changed"] is True
    assert diff["metadata_delta"]["left_provider"] == "deterministic-local"
    assert diff["metadata_delta"]["right_provider"] == "alternate-local"


def test_replay_and_compare_enforce_project_isolation_and_404s(client: TestClient) -> None:
    proj_a = client.post("/api/v1/projects", json={"name": "Replay Iso A"}).json()
    proj_b = client.post("/api/v1/projects", json={"name": "Replay Iso B"}).json()

    pkg_a = client.post(
        "/api/v1/context-packages",
        json={"project_id": proj_a["id"], "query": "alpha", "limit": 3},
    ).json()
    pkg_b = client.post(
        "/api/v1/context-packages",
        json={"project_id": proj_b["id"], "query": "beta", "limit": 3},
    ).json()

    assert client.post("/api/v1/context-packages/missing/replay").status_code == 404
    assert client.post(
        f"/api/v1/context-packages/{pkg_a['id']}/replay",
        json={"project_id": proj_b["id"]},
    ).status_code == 404

    assert client.get(
        "/api/v1/context-packages/compare",
        params={"left_id": "missing", "right_id": pkg_a["id"]},
    ).status_code == 404
    assert client.get(
        "/api/v1/context-packages/compare",
        params={"left_id": pkg_a["id"], "right_id": pkg_b["id"], "project_id": proj_a["id"]},
    ).status_code == 404
    assert client.get(
        "/api/v1/context-packages/compare",
        params={"left_id": pkg_a["id"], "right_id": pkg_b["id"]},
    ).status_code == 400


def test_package_level_issue_with_changed_figure_counts_as_persisting() -> None:
    package = SimpleNamespace(
        id="pkg", project_id="proj", query="q", limit_count=5, package_metadata={}
    )

    def coverage_issue(figure: str) -> SimpleNamespace:
        return SimpleNamespace(
            rule="insufficient_query_term_coverage",
            category="coverage",
            severity="warning",
            message=f"Query term coverage ({figure}) is below the configured minimum (0.50).",
            evidence=[{"package_id": "pkg", "query_term_coverage": float(figure)}],
        )

    left_run = SimpleNamespace(id="run-left", status="issues_found", issues=[coverage_issue("0.20")])
    right_run = SimpleNamespace(id="run-right", status="issues_found", issues=[coverage_issue("0.40")])

    result = compare_context_packages(
        package, [], package, [], left_validation=left_run, right_validation=right_run
    )

    assert result["summary"]["issues_persisting"] == 1
    assert result["summary"]["issues_added"] == 0
    assert result["summary"]["issues_resolved"] == 0
    assert "0.40" in result["validation_delta"]["persisting_issues"][0]["message"]
