# ContextOS Project Handoff

**Purpose:** Give a new AI coding agent enough verified product, architecture, repository, environment, and next-step context to continue development without relying on prior chat history.

**Repository:** https://github.com/MouadAH2003/ContextOS  
**Default branch:** `main`  
**Verified local baseline:** commit `68279ca` (`Use environment-sourced local credentials`)  
**Last verified tests:** `12 passed, 3 warnings` using the project Python 3.12.7 virtual environment.  
**Handoff status:** Phases 0–3 are implemented; Phase 4 is planned but has not started in code.

---

## 1. Product and Intent

ContextOS is a local-first, developer-focused context reliability and inspection platform for AI/RAG applications. It aims to help a developer answer:

- What information was supplied to the model?
- Which source, document, and version did each item come from?
- Is the evidence current, relevant, duplicated, conflicting, or incomplete?
- Can the exact assembled context be inspected and replayed?

The initial product is a Context Debugger, not a general-purpose AI platform. Its core promise is inspectable, explainable, provenance-linked context. The project is intended to remain a useful, lightweight open-source core; avoid adding hosted services, microservices, mandatory LLM calls, mandatory GPU requirements, or broad enterprise features without a validated need.

## 2. Current Verified State

### Completed

- **Phase 0:** Product research and definition documents exist: PRD, architecture proposal, technical decisions, competitive analysis, and roadmap.
- **Phase 1:** FastAPI/SQLAlchemy backend, project model/API, health endpoint, PostgreSQL Compose configuration, environment-based settings, Alembic setup, and tests.
- **Phase 2:** Project-scoped source/document creation, text line-ending normalization, JSON validation and canonicalization, initial version creation, source timestamps/URIs, and SHA-256 fingerprints.
- **Phase 3:** Deterministic chunking with overlap and offsets, chunk hashes and provenance, deterministic local embeddings, lexical/semantic hybrid ranking, persisted context-package snapshots, package listing/inspection, and project-isolated retrieval.
- Public GitHub repository has an MIT license. Recent credential hardening removed the committed PostgreSQL password and signing-key placeholder. The worktree was clean after commit `68279ca` was pushed.

### Not implemented yet

- Phase 4 validation runs, validation issues, freshness rules, duplicate analysis, contradiction analysis, evidence coverage, or validation-report APIs.
- Frontend/dashboard.
- User authentication or authorization. Project scoping is data filtering, not an access-control boundary.
- PDF, file-upload, or PostgreSQL-record ingestion adapters. Current ingestion is API-driven text/JSON content.
- A real external embedding provider integration.
- Actual pgvector column/vector index and database-side vector queries.
- Verified PostgreSQL/container execution in the current Windows environment. Docker was unavailable during manual validation; tests ran with SQLite.

## 3. Stack and Repository Layout

- Python 3.12.7
- FastAPI 0.115.0
- SQLAlchemy 2.0.35
- Pydantic 2.9.2 / pydantic-settings 2.5.2
- Alembic 1.13.3
- PostgreSQL 16 with a pgvector-enabled image defined in Compose
- SQLite for tests and lightweight local execution
- pytest 8.3.3

Key paths:

- `backend/app/main.py`: FastAPI app and router registration. Startup currently calls `Base.metadata.create_all()` inside a broad exception handler.
- `backend/app/core/config.py`: settings. Current defaults are SQLite and `SECRET_KEY=None`; settings are read from `.env`.
- `backend/app/core/database.py`: SQLAlchemy engine/session/Base.
- `backend/app/models/`: project, source, document/version, chunk, and retrieval models.
- `backend/app/api/routes/`: health, projects, sources, documents, chunks, retrieval APIs.
- `backend/app/services/`: content normalization, chunking, deterministic embeddings.
- `backend/app/schemas/`: Pydantic request/response types.
- `backend/migrations/versions/`: provenance, chunks, and retrieval schema revisions.
- `backend/tests/`: health, project, ingestion, chunk, retrieval, and migration tests.
- `scripts/validate_product.py`: end-to-end live API smoke validator.
- `docs/product/ROADMAP.md`: roadmap and acceptance intent.
- `README.md`: local setup and API/test commands.

Read the current source, not only this handoff, before modifying code; repository files are authoritative.

## 4. Existing API Surface

All routes are under `/api/v1`:

- `GET /health`
- `GET|POST /projects`
- `GET|POST /sources`
- `GET|POST /documents`
- `GET|POST /documents/{document_id}/chunks`
- `POST /documents/{document_id}/embeddings`
- `POST /context-packages`
- `GET /context-packages?project_id={project_id}`
- `GET /context-packages/{package_id}`

Document creation creates its initial version. Chunk records preserve project/document/version/source identifiers, source URI/time, offsets, and content hash. Retrieval saves context items as snapshots with content and provenance.

## 5. Retrieval Implementation Notes and Limits

`backend/app/services/embeddings.py` implements a deterministic 32-dimensional hashed-token vector. It is an offline/test provider, not a semantic embedding model. `chunk_embeddings.vector_json` is a SQLAlchemy JSON column. Retrieval currently loads the project’s embeddings, computes lexical overlap and cosine similarity in Python, and combines them as `0.75 * lexical + 0.25 * positive_cosine`.

This gives a deterministic baseline and keeps SQLite functional. Do not describe the current path as pgvector-backed vector search: pgvector is only prepared at the container-image level. A future PostgreSQL/pgvector implementation should be an explicit, independently tested change with migrations and a SQLite-compatible fallback if SQLite remains supported.

The retrieval implementation performs per-embedding chunk lookup and may need query-efficiency work later. Avoid mixing such optimization into Phase 4 unless a validation requirement depends on it.

## 6. Environment and Commands

Windows workspace used for the last verification:

`C:\Users\lenovo\Desktop\contextos`

Python virtual environment:

`C:\Users\lenovo\Desktop\contextos\.venv\Scripts\python.exe`

Run tests from `backend`:

```powershell
cd C:\Users\lenovo\Desktop\contextos\backend
..\.venv\Scripts\python.exe -m pytest -q
```

Start local SQLite API in PowerShell from `backend`:

```powershell
$env:DATABASE_URL = 'sqlite:///./contextos.db'
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive API docs: `http://127.0.0.1:8000/docs`.

Automated live product check from repository root (API must already be running):

```powershell
..\.venv\Scripts\python.exe .\scripts\validate_product.py
```

The smoke script creates uniquely named resources each run and checks project/source/document creation, chunks, provenance, embedding idempotency, package creation/inspection, and malformed JSON rejection. The last confirmed run reported 17 checks passing. This is a smoke test, not a substitute for the full backend test suite.

### PostgreSQL local configuration

`docker-compose.yml` now requires `POSTGRES_PASSWORD` to be set in the root `.env`; do not commit `.env`. `.env.example` contains blank secret values and a credential-template URL. The app defaults to SQLite if `DATABASE_URL` is not set. Docker Desktop is not assumed; the previous Windows environment did not have Docker CLI available.

## 7. Migration Caveat

There is no full initial-schema migration. The existing revisions primarily alter/add Phase 2/3 structures and expect foundational tables in some migration paths. Fresh local startup relies on `Base.metadata.create_all()`; README language around applying Alembic migrations should be treated cautiously until a clean-database migration test is added. Before changing migration strategy, inspect and test both:

1. `alembic upgrade head` against a truly empty database.
2. Upgrade of a database containing the older schema/data.

Do not drop or reset a user database to make tests pass.

## 8. Phase 4 Objective

Build a deterministic, explainable context validation layer. Validation must consume a **persisted context-package snapshot** and its saved items, not silently rerun retrieval or derive evidence from mutable current documents. Findings should preserve links to package item, chunk, document, document version, source, source URI, and source timestamp.

No LLM should be required for the initial Phase 4 implementation. Distinguish deterministic findings from any future statistical/semantic analysis. Missing timestamps must be reported as missing/unknown, never assumed fresh.

### Recommended first implementation slice

1. Add `ValidationRun` and `ValidationIssue` ORM models and Pydantic schemas.
2. Add a deterministic validation service independent of FastAPI route logic.
3. Implement package provenance completeness checks and configurable source-timestamp freshness checks.
4. Persist the run and its issues atomically.
5. Add APIs:
   - `POST /api/v1/context-packages/{package_id}/validate`
   - `GET /api/v1/validation-runs/{run_id}`
   - Optionally `GET /api/v1/context-packages/{package_id}/validation-runs`
6. Add migration and test fixtures for these tables.
7. Test a fresh item, stale item, missing timestamp, missing source URI, missing provenance, empty package, nonexistent package, and package/project isolation.

Potential response contract (finalize with local style before implementing):

```json
{
  "id": "run-id",
  "package_id": "package-id",
  "status": "issues_found",
  "created_at": "timestamp",
  "summary": {"issues": 1, "errors": 0, "warnings": 1},
  "issues": [
    {
      "id": "issue-id",
      "category": "freshness",
      "severity": "warning",
      "message": "Source evidence is older than the configured maximum age.",
      "evidence": [{"context_item_id": "item-id", "document_id": "doc-id", "source_timestamp": "timestamp"}],
      "remediation": "Review the source and ingest a current version if available."
    }
  ]
}
```

Keep stored status/summary enums constrained and deterministic. Decide and document whether source age is computed relative to an explicit `as_of` request value or UTC now; an explicit `as_of` is preferable for repeatable tests. Keep configurable maximum age in request or policy settings, with a conservative bounded value.

### Later Phase 4 increments

After provenance/freshness and persistence are stable:

- Exact duplicate detection by canonical content hash.
- Relevance threshold warnings using saved item relevance scores.
- Structured contradictions only for well-defined structured claims; show both claims and provenance. Do not claim arbitrary free text has been semantically contradicted without a defined extractor.
- Evidence coverage metrics with clear definitions and limits.
- Near-duplicate/overlap detection as a distinct check from exact duplicate hashes.

## 9. Engineering Constraints for the Next Agent

- Start with a focused read of current code and tests, then state one testable hypothesis/check before edits.
- Use test-first development for each validation behavior.
- Keep modules small and match existing FastAPI/SQLAlchemy/Pydantic patterns.
- Preserve project scoping in all queries and API responses.
- SQLAlchemy declarative attribute `metadata` is reserved: use names such as `issue_metadata` and map the database column to `metadata` only if needed.
- Commit no secrets, local databases, cache directories, or virtual environments.
- Do not silently swallow database startup failures as proof the application is healthy; improve that separately with explicit readiness/error behavior if in scope.
- Do not change unrelated retrieval behavior or start frontend work during Phase 4.
- After implementation, run focused validation tests and the complete backend suite.
- Do not claim PostgreSQL/pgvector behavior was verified unless it was actually run against PostgreSQL.

## 10. Repository and Release Context

The project is public on GitHub under `MouadAH2003/ContextOS`, currently MIT licensed. Last confirmed published commit at handoff preparation: `68279ca`. The GitHub About description/topics were not changed during the prior session because the browser session was signed out. Desired metadata:

- Description: `Local-first platform for inspectable, traceable AI context packages`
- Topics: `fastapi`, `postgresql`, `pgvector`, `llm`, `rag`, `python`

Do not assume these About fields have already been applied; check the repository page.

## 11. Suggested First Prompt to the Next Agent

> Read `docs/PROJECT_HANDOFF.md`, then inspect the repository and current Git status. Continue Phase 4 by implementing only the first deterministic validation slice: persisted validation runs/issues plus package provenance completeness and timestamp freshness checks. Begin with focused tests and current-model review. Validation must consume immutable saved context-package items, preserve their evidence/provenance, support reproducible `as_of` testing, and remain project-scoped. Add migration coverage. Do not introduce LLM dependencies, frontend work, or claim pgvector/PostgreSQL support is tested. Run focused tests and the full backend suite, and report any migration/runtime limitations honestly.
