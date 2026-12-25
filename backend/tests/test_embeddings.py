from __future__ import annotations

import sys

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.main import app
from app.services.embeddings import (
    DeterministicProvider,
    SemanticProvider,
    cosine_similarity,
    get_embedding_provider,
)


class ReversedProvider(DeterministicProvider):
    """Stands in for a second model: same size, but its vectors mean something else."""

    name = "reversed"
    semantic_weight = 0.5

    def embed(self, texts):
        return [vector[::-1] for vector in super().embed(texts)]


@pytest.fixture()
def use_provider():
    def choose(provider) -> None:
        app.dependency_overrides[get_embedding_provider] = lambda: provider

    yield choose
    app.dependency_overrides.pop(get_embedding_provider, None)


def add_document(client, project_id: str, source_id: str, content: str) -> str:
    document = client.post("/api/v1/documents", json={
        "project_id": project_id,
        "source_id": source_id,
        "title": "Document",
        "content_type": "text",
        "content": content,
    }).json()
    client.post(f"/api/v1/documents/{document['id']}/chunks", json={})
    return document["id"]


@pytest.fixture()
def project(client):
    project = client.post("/api/v1/projects", json={"name": "Embeddings"}).json()
    source = client.post("/api/v1/sources", json={
        "project_id": project["id"], "name": "wiki", "source_type": "text"
    }).json()
    return project["id"], source["id"]


def build_package(client, project_id: str, query: str) -> dict:
    response = client.post("/api/v1/context-packages", json={"project_id": project_id, "query": query})
    assert response.status_code == 201
    return response.json()


def test_deterministic_provider_is_the_default() -> None:
    assert Settings(_env_file=None).EMBEDDING_PROVIDER == "deterministic"


def test_unknown_provider_is_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, EMBEDDING_PROVIDER="magic")


def test_semantic_provider_says_what_to_install(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "fastembed", None)
    with pytest.raises(RuntimeError, match="requirements-semantic.txt"):
        SemanticProvider("any-model")


def test_deterministic_vectors_match_on_words() -> None:
    refund, same, other = DeterministicProvider().embed(["refund policy", "Policy: REFUND", "shipping"])
    assert cosine_similarity(refund, same) == pytest.approx(1.0)
    assert cosine_similarity(refund, other) < 0.9


def test_package_records_how_it_was_ranked(client, project) -> None:
    project_id, source_id = project
    document_id = add_document(client, project_id, source_id, "Refund policy")
    client.post(f"/api/v1/documents/{document_id}/embeddings")

    package = build_package(client, project_id, "refund window")
    assert package["metadata"]["provider"] == "deterministic-local"
    assert package["metadata"]["semantic_weight"] == 0.25

    item = package["items"][0]
    scores = item["metadata"]
    assert scores["lexical_score"] == 0.5
    expected = 0.75 * scores["lexical_score"] + 0.25 * scores["semantic_score"]
    assert item["relevance_score"] == pytest.approx(expected, abs=1e-5)
    assert client.get(f"/api/v1/context-packages/{package['id']}").json() == package


def test_changing_the_provider_replaces_old_vectors(client, project, use_provider) -> None:
    project_id, source_id = project
    document_id = add_document(client, project_id, source_id, "Refund policy")
    embed_url = f"/api/v1/documents/{document_id}/embeddings"
    assert client.post(embed_url).json()["created"] == 1

    use_provider(ReversedProvider())
    # The old vector would score differently against a query from the new provider.
    package = build_package(client, project_id, "refund policy")
    assert package["metadata"]["provider"] == "reversed"
    assert package["items"][0]["metadata"]["semantic_score"] == pytest.approx(1.0)

    result = client.post(embed_url).json()
    assert (result["created"], result["updated"]) == (0, 0)

    use_provider(DeterministicProvider())
    result = client.post(embed_url).json()
    assert (result["created"], result["updated"]) == (0, 1)
    assert result["provider"] == "deterministic-local"
