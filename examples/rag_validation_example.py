"""Minimal RAG integration example using ContextOS as a pre-generation gate.

Run with the ContextOS API already running on http://127.0.0.1:8000:
    python examples/rag_validation_example.py

Uses only the Python standard library and requires no LLM or API key.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API_BASE_URL = os.environ.get("CONTEXTOS_API_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")


def api_call(method: str, path: str, body: dict | None = None) -> dict | list:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(f"{API_BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=15) as response:  # noqa: S310 - local demo client
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        payload = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} failed with HTTP {error.code}: {payload}") from error


def ingest_chunk_embed(
    project_id: str,
    source_id: str,
    title: str,
    content: str,
    source_timestamp: str,
) -> dict:
    doc = api_call(
        "POST",
        "/documents",
        {
            "project_id": project_id,
            "source_id": source_id,
            "title": title,
            "content_type": "text",
            "content": content,
            "source_timestamp": source_timestamp,
        },
    )
    assert isinstance(doc, dict)
    api_call("POST", f"/documents/{doc['id']}/chunks", {"chunk_size": 400, "overlap": 50})
    api_call("POST", f"/documents/{doc['id']}/embeddings")
    return doc


def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    project = api_call(
        "POST",
        "/projects",
        {"name": f"RAG Pre-flight Example {suffix}", "description": "Phase 6 example"},
    )
    assert isinstance(project, dict)
    project_id = project["id"]

    source = api_call(
        "POST",
        "/sources",
        {
            "project_id": project_id,
            "name": "policy-wiki",
            "source_type": "text",
            "location": "https://wiki.example.com/refunds",
        },
    )
    assert isinstance(source, dict)
    source_id = source["id"]

    # 1. Ingest two conflicting policy notes.
    ingest_chunk_embed(
        project_id,
        source_id,
        "Refund Policy (old)",
        "policy_id: refunds\nrefund_window: 30 days",
        "2026-10-01T10:00:00Z",
    )
    ingest_chunk_embed(
        project_id,
        source_id,
        "Refund Policy (draft)",
        "policy_id: refunds\nrefund_window: 14 days",
        "2026-10-19T10:00:00Z",
    )

    # 2. Assemble context before calling your LLM.
    original = api_call(
        "POST",
        "/context-packages",
        {"project_id": project_id, "query": "refund window policy", "limit": 5},
    )
    assert isinstance(original, dict)

    # 3. Validate deterministically as a pre-generation gate.
    first_run = api_call(
        "POST",
        f"/context-packages/{original['id']}/validate",
        {"project_id": project_id, "as_of": "2026-10-20T10:00:00Z", "max_age_hours": 168},
    )
    assert isinstance(first_run, dict)
    print(f"Initial validation: {first_run['status']} ({first_run['summary']})")
    if first_run["summary"]["errors"] > 0:
        print("Gate BLOCKED sending context to the model because errors were found:")
        for issue in first_run["issues"]:
            if issue["severity"] == "error":
                print(f"  - [{issue['rule']}] {issue['message']}")

    # 4. Ingest an authoritative clarification, replay the package, and compare.
    ingest_chunk_embed(
        project_id,
        source_id,
        "Refund Escalation SLA",
        "policy_id: refunds\nescalation_sla: 24 hours",
        "2026-10-20T09:00:00Z",
    )
    replayed = api_call(
        "POST",
        f"/context-packages/{original['id']}/replay",
        {"project_id": project_id},
    )
    assert isinstance(replayed, dict)

    api_call(
        "POST",
        f"/context-packages/{replayed['id']}/validate",
        {"project_id": project_id, "as_of": "2026-10-20T10:00:00Z", "max_age_hours": 168},
    )
    diff = api_call(
        "GET",
        f"/context-packages/compare?left_id={original['id']}&right_id={replayed['id']}&project_id={project_id}",
    )
    assert isinstance(diff, dict)
    print("\nReplay comparison summary:")
    print(json.dumps(diff["summary"], indent=2))
    print(f"\nInspect both snapshots in the UI for project: {project['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
