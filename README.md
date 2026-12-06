# ContextOS

This workspace contains the Phase 1 foundation, the initial Phase 2 ingestion pipeline, and the Phase 3 context retrieval engine for ContextOS.

## Included documents

- [docs/research/COMPETITIVE_ANALYSIS.md](docs/research/COMPETITIVE_ANALYSIS.md)
- [docs/product/PRD.md](docs/product/PRD.md)
- [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md)
- [docs/architecture/TECHNICAL_DECISIONS.md](docs/architecture/TECHNICAL_DECISIONS.md)
- [docs/product/ROADMAP.md](docs/product/ROADMAP.md)

## Foundation and ingestion

The repository includes:

- FastAPI backend structure
- SQLAlchemy models and schema layer
- PostgreSQL with pgvector-enabled Docker image
- Alembic migrations
- Project, source, document, and version APIs
- JSON/text normalization and provenance fingerprints
- Document chunking and chunk persistence
- Deterministic local embeddings and provider abstraction
- Lexical-semantic retrieval
- Immutable context-package snapshots
- Project-isolated retrieval and inspection APIs
- pytest coverage

## Quick start

1. Create a local environment file and set a private PostgreSQL password:
   ```bash
   cp .env.example .env
   ```
2. Start Postgres:
   ```bash
   docker compose up -d postgres
   ```
3. Install backend dependencies and configure the backend environment:
   ```bash
   cd backend
   cp ../.env .env
   python -m pip install -r requirements.txt
   ```
4. Apply migrations to an existing database:
   ```bash
   alembic upgrade head
   ```
   New databases are initialized on API startup.
5. Run the API:
   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
6. Verify the health endpoint:
   ```bash
   curl http://localhost:8000/api/v1/health
   ```

## Testing

```bash
cd backend
pytest -q
```

## Automated product validation

With the API running on `http://127.0.0.1:8000`, run:

```bash
python scripts/validate_product.py
```

This smoke test creates a project, source, document, chunks, embeddings, and a context package. It verifies retrieval provenance, embedding idempotency, package inspection, and malformed JSON rejection.

## Core APIs

- `/api/v1/projects`
- `/api/v1/sources`
- `/api/v1/documents`
- `/api/v1/documents/{document_id}/chunks`
- `/api/v1/documents/{document_id}/embeddings`
- `/api/v1/context-packages`

## Phase 3 retrieval

Documents can be chunked, embedded with the deterministic local provider, searched through lexical-semantic hybrid ranking, and assembled into persisted, project-scoped context packages. Each package item preserves document, version, source, URI, timestamp, rank, and relevance metadata.
