"""Checks retrieval with the real embedding model.

Each question is worded differently from the document that answers it. The set is
small and written for this project: it shows that the semantic provider does what
it is for, and is not a benchmark. Skipped unless requirements-semantic.txt is
installed; run with -s to see the scores.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.main import app
from app.services.embeddings import DeterministicProvider, SemanticProvider, get_embedding_provider

pytest.importorskip("fastembed")

DOCUMENTS = {
    "refunds": "Refund policy. Purchases can be returned within 30 days for a full refund to the original payment method.",
    "shipping": "Shipping times. Standard delivery takes three to five business days. Express orders arrive the next day.",
    "passwords": "Account security. Reset a forgotten password from the login page. Passwords must have at least 12 characters.",
    "invoices": "Billing. Invoices are issued on the first of each month and are due within 14 days.",
    "support": "Support hours. The help desk is open Monday to Friday from 9:00 to 17:00.",
    "retention": "Data retention. Backups are kept for 90 days and are then deleted permanently.",
    "leave": "Time off. Employees get 25 days of paid leave per year and must request it two weeks ahead.",
    "incidents": "Incident response. Report an outage in the operations channel and page the on-call engineer.",
}

QUESTIONS = {
    "How do I get my money back?": "refunds",
    "When will my package get here?": "shipping",
    "I can't sign in to my profile anymore": "passwords",
    "What is the deadline to pay the bill?": "invoices",
    "Can I talk to someone on Saturday?": "support",
    "How long do you store old copies of our files?": "retention",
    "How much vacation do staff have?": "leave",
    "The website is down, who should I tell?": "incidents",
}


@pytest.fixture(scope="module")
def semantic() -> SemanticProvider:
    return SemanticProvider(Settings(_env_file=None).EMBEDDING_MODEL)


def answer_all(client, provider) -> tuple[int, dict]:
    """Ask every question. Returns how many had the right document first, and the packages."""
    app.dependency_overrides[get_embedding_provider] = lambda: provider
    try:
        project = client.post("/api/v1/projects", json={"name": f"Help center, {provider.name}"}).json()
        source = client.post("/api/v1/sources", json={
            "project_id": project["id"], "name": "wiki", "source_type": "text"
        }).json()
        names = {}
        for name, content in DOCUMENTS.items():
            document = client.post("/api/v1/documents", json={
                "project_id": project["id"],
                "source_id": source["id"],
                "title": name,
                "content_type": "text",
                "content": content,
            }).json()
            names[document["id"]] = name
            client.post(f"/api/v1/documents/{document['id']}/chunks", json={})
            client.post(f"/api/v1/documents/{document['id']}/embeddings")

        correct = 0
        packages = {}
        print(f"\n{provider.name}")
        for question, expected in QUESTIONS.items():
            package = client.post("/api/v1/context-packages", json={
                "project_id": project["id"], "query": question, "limit": 3
            }).json()
            packages[question] = package
            found = [(names[item["document_id"]], item["relevance_score"]) for item in package["items"]]
            is_correct = bool(found) and found[0][0] == expected
            correct += is_correct
            print(f"  {'ok  ' if is_correct else 'MISS'} {question} -> {found}")
        print(f"  {correct} of {len(QUESTIONS)}")
        return correct, packages
    finally:
        app.dependency_overrides.pop(get_embedding_provider, None)


def test_finds_answers_worded_differently(client, semantic) -> None:
    exact_words, _ = answer_all(client, DeterministicProvider())
    by_meaning, packages = answer_all(client, semantic)

    assert by_meaning >= len(QUESTIONS) - 1
    assert by_meaning > exact_words
    metadata = next(iter(packages.values()))["metadata"]
    assert metadata["provider"] == "fastembed:sentence-transformers/all-MiniLM-L6-v2"


def test_model_has_the_expected_size(semantic) -> None:
    vectors = semantic.embed(["one text", "another text"])
    assert semantic.dimensions == 384
    assert [len(vector) for vector in vectors] == [384, 384]
    assert semantic.embed([]) == []
