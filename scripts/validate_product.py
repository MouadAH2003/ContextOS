import json
import sys
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000/api/v1"


def request(method: str, path: str, body: dict | None = None) -> tuple[int, dict | list]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        payload = json.loads(error.read().decode("utf-8"))
        return error.code, payload


def assert_status(label: str, actual: int, expected: int) -> bool:
    passed = actual == expected
    print(f"{'PASS' if passed else 'FAIL'} - {label}: HTTP {actual} (expected {expected})")
    return passed


def main() -> int:
    passed = 0
    failed = 0

    def check(label: str, actual: int, expected: int) -> None:
        nonlocal passed, failed
        if assert_status(label, actual, expected):
            passed += 1
        else:
            failed += 1

    health_status, health = request("GET", "/health")
    check("health endpoint", health_status, 200)

    run_suffix = uuid.uuid4().hex[:8]
    status, project = request("POST", "/projects", {
        "name": f"Automated Product Validation {run_suffix}",
        "description": "End-to-end local validation run",
    })
    check("create project", status, 201)
    project_id = project.get("id") if isinstance(project, dict) else None

    if project_id:
        status, source = request("POST", "/sources", {
            "project_id": project_id,
            "name": f"customer-support-policy-{run_suffix}",
            "source_type": "text",
            "location": "./data/customer-support-policy.txt",
            "source_metadata": {"owner": "support", "format": "text"},
        })
        check("create source", status, 201)
        source_id = source.get("id") if isinstance(source, dict) else None
    else:
        source_id = None
        print("SKIP - create source: no project ID")

    if project_id and source_id:
        status, document = request("POST", "/documents", {
            "project_id": project_id,
            "source_id": source_id,
            "title": "Customer Support Policy",
            "content_type": "text",
            "content": "Active customers receive priority support. Cancelled customers are archived. Refund investigations are completed within five business days.",
            "source_timestamp": "2026-10-15T10:00:00Z",
            "metadata": {"origin": "automated-validation", "reviewed": True},
        })
        check("create document", status, 201)
        document_id = document.get("id") if isinstance(document, dict) else None
    else:
        document_id = None
        print("SKIP - create document: missing project or source ID")

    if document_id:
        status, chunks = request("POST", f"/documents/{document_id}/chunks", {
            "chunk_size": 60,
            "overlap": 10,
        })
        check("create chunks", status, 201)
        chunks_passed = isinstance(chunks, list) and len(chunks) >= 1
        print(f"{'PASS' if chunks_passed else 'FAIL'} - chunk generation produced {len(chunks) if isinstance(chunks, list) else 0} chunks")
        if chunks_passed:
            passed += 1
        else:
            failed += 1

        if chunks_passed:
            first_chunk = chunks[0]
            provenance = all(first_chunk.get(field) is not None for field in (
                "project_id", "document_id", "document_version_id", "source_id", "source_uri", "content_sha256"
            ))
            print(f"{'PASS' if provenance else 'FAIL'} - first chunk contains complete provenance")
            if provenance:
                passed += 1
            else:
                failed += 1

        status, embeddings = request("POST", f"/documents/{document_id}/embeddings")
        check("create embeddings", status, 201)
        embeddings_created = isinstance(embeddings, dict) and embeddings.get("created", 0) >= 1
        print(f"{'PASS' if embeddings_created else 'FAIL'} - embeddings endpoint created at least one vector")
        if embeddings_created:
            passed += 1
        else:
            failed += 1

        status, second_embeddings = request("POST", f"/documents/{document_id}/embeddings")
        check("embedding idempotency request", status, 201)
        idempotent = isinstance(second_embeddings, dict) and second_embeddings.get("created") == 0
        print(f"{'PASS' if idempotent else 'FAIL'} - repeated embedding creation creates zero duplicates")
        if idempotent:
            passed += 1
        else:
            failed += 1
    else:
        print("SKIP - chunk, embedding, and package checks: no document ID")

    if project_id:
        status, package = request("POST", "/context-packages", {
            "project_id": project_id,
            "query": "active customer support",
            "limit": 3,
        })
        check("assemble context package", status, 201)
        package_passed = isinstance(package, dict) and len(package.get("items", [])) >= 1
        print(f"{'PASS' if package_passed else 'FAIL'} - context package contains at least one item")
        if package_passed:
            passed += 1
        else:
            failed += 1

        if package_passed:
            item = package["items"][0]
            item_provenance = all(item.get(field) is not None for field in (
                "project_id", "document_id", "document_version_id", "source_id", "source_uri", "content", "rank"
            ))
            print(f"{'PASS' if item_provenance else 'FAIL'} - package item contains complete provenance")
            if item_provenance:
                passed += 1
            else:
                failed += 1

            package_id = package.get("id")
            status, inspected = request("GET", f"/context-packages/{package_id}")
            check("inspect context package", status, 200)
            inspect_passed = isinstance(inspected, dict) and inspected.get("id") == package_id
            print(f"{'PASS' if inspect_passed else 'FAIL'} - inspected package retains its identity")
            if inspect_passed:
                passed += 1
            else:
                failed += 1

            status, validation_run = request(
                "POST",
                f"/context-packages/{package_id}/validate",
                {
                    "project_id": project_id,
                    "as_of": "2026-10-16T10:00:00Z",
                    "max_age_hours": 48,
                    "min_relevance_score": 0.2,
                    "min_query_coverage": 0.5,
                },
            )
            check("validate context package", status, 201)
            run_id = validation_run.get("id") if isinstance(validation_run, dict) else None
            val_ok = (
                isinstance(validation_run, dict)
                and validation_run.get("package_id") == package_id
                and validation_run.get("status") in {"passed", "issues_found"}
                and isinstance(validation_run.get("coverage"), dict)
            )
            print(f"{'PASS' if val_ok else 'FAIL'} - validation run returns status and coverage metrics")
            if val_ok:
                passed += 1
            else:
                failed += 1

            if run_id:
                status, fetched_run = request(
                    "GET",
                    f"/validation-runs/{run_id}?project_id={project_id}",
                )
                check("inspect validation run", status, 200)
                status, listed_runs = request(
                    "GET",
                    f"/context-packages/{package_id}/validation-runs?project_id={project_id}",
                )
                check("list package validation runs", status, 200)
                listed_ok = isinstance(listed_runs, list) and any(
                    entry.get("id") == run_id for entry in listed_runs
                )
                print(f"{'PASS' if listed_ok else 'FAIL'} - validation run appears in package run history")
                if listed_ok:
                    passed += 1
                else:
                    failed += 1

            status, replayed = request(
                "POST",
                f"/context-packages/{package_id}/replay",
                {"project_id": project_id},
            )
            check("replay context package", status, 201)
            replayed_id = replayed.get("id") if isinstance(replayed, dict) else None
            replay_ok = (
                isinstance(replayed, dict)
                and replayed_id != package_id
                and isinstance(replayed.get("metadata"), dict)
                and replayed["metadata"].get("replayed_from_package_id") == package_id
            )
            print(f"{'PASS' if replay_ok else 'FAIL'} - replayed package links back to original snapshot")
            if replay_ok:
                passed += 1
            else:
                failed += 1

            if replayed_id:
                status, comparison = request(
                    "GET",
                    f"/context-packages/compare?left_id={package_id}&right_id={replayed_id}&project_id={project_id}",
                )
                check("compare context packages", status, 200)
                compare_ok = (
                    isinstance(comparison, dict)
                    and comparison.get("left_package_id") == package_id
                    and comparison.get("right_package_id") == replayed_id
                    and isinstance(comparison.get("summary"), dict)
                )
                print(f"{'PASS' if compare_ok else 'FAIL'} - package comparison returns deterministic diff summary")
                if compare_ok:
                    passed += 1
                else:
                    failed += 1

        status, invalid_json = request("POST", "/documents", {
            "project_id": project_id,
            "source_id": source_id,
            "title": "Invalid JSON Validation",
            "content_type": "json",
            "content": '{"missing": }',
        })
        check("reject malformed JSON", status, 422)
    else:
        print("SKIP - context package and invalid JSON checks: no project ID")

    print("\nValidation summary")
    print(json.dumps({
        "passed": passed,
        "failed": failed,
        "project_id": project_id,
        "source_id": source_id,
        "document_id": document_id,
    }, indent=2))

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
