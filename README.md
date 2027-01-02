# ContextOS

**See exactly what context your AI app is using, where it came from, and whether you can trust it.**

[![CI](https://github.com/MouadAH2003/ContextOS/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/MouadAH2003/ContextOS/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12 | 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue.svg)](.github/workflows/ci.yml)

https://github.com/user-attachments/assets/a5a409f8-57fd-4e46-b1b6-5fbdecb455f7

<sub>ContextOS in 100 seconds. Turn the sound on for the music.</sub>

ContextOS is a local-first context debugger for RAG and agent systems. It ingests your documents, assembles the context package a model would receive for a query, saves that package as an immutable snapshot with full provenance, and then validates it: stale facts, missing sources, duplicates, low relevance, weak query coverage and sources that contradict each other. The **Context Inspector** web UI puts the package, its provenance and every issue on one screen.

<!-- SCREENSHOT: Context Inspector
     Save the image as docs/images/context-inspector.png and replace this comment with:
     ![Context Inspector](docs/images/context-inspector.png)
-->

---

## Contents

- [Why ContextOS](#why-contextos)
- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Embedding providers](#embedding-providers)
- [Using the API](#using-the-api)
- [MCP server](#mcp-server)
- [Validation rules](#validation-rules)
- [Testing and CI](#testing-and-ci)
- [Project structure](#project-structure)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [License](#license)

## Why ContextOS

When an AI answer is wrong, the cause is often the context, not the model. Tracing and evaluation tools show what the model did and how good the output was. They rarely answer the questions that come first:

- What context was actually supplied for this query?
- Which document, version and source did each piece come from?
- Is any of it out of date?
- Do two sources disagree about the same fact?
- Does the retrieved evidence even cover the question?

ContextOS answers those questions by treating the context package itself as something you can inspect, store and validate.

## Features

**Ingestion with provenance**
- Projects, sources and documents, with every document tied to a source in the same project.
- Text and JSON content. JSON is normalized to a canonical form, and every document and chunk gets a SHA-256 fingerprint.
- Document versions, with the source URI and source timestamp carried through to every chunk.

**Retrieval and context packages**
- Configurable chunking (size and overlap) that records character offsets.
- Two embedding providers, both local and without an API key: a deterministic one that matches exact words (the default), and a semantic one that matches meaning ([how to choose](#embedding-providers)). Embedding the same document twice creates no duplicates.
- Hybrid ranking that mixes word overlap with cosine similarity. Each package records its provider and weights, and each item its two scores.
- Context packages saved as immutable snapshots. Each item keeps its document, version, source, URI, timestamp, rank and relevance score.
- Retrieval only searches the requesting project, and sources, documents and packages can all be filtered by project.

**Validation engine**
- 12 deterministic rules across provenance, freshness, duplication, relevance, contradictions, coverage and completeness ([full list below](#validation-rules)).
- Contradiction detection on structured claims, from JSON objects and from `key: value` or `key = value` lines.
- Policy settings per run: `as_of`, `max_age_hours`, `min_relevance_score`, `near_duplicate_threshold` and `min_query_coverage`.
- Every issue carries a severity, category, rule, evidence and a suggested fix. Runs are saved, so results can be reviewed later.
- Coverage metrics: unique documents and sources, items with full provenance and timestamps, query terms covered and missed, mean relevance.

**Context Inspector (web UI)**
- Create projects and sources, and ingest documents (chunked and embedded automatically).
- Assemble a context package from a query, replay any saved package, and browse earlier packages.
- Compare two packages side by side to see added, removed and changed items, score/rank deltas, provider changes and validation issue deltas.
- View each package's provider and weighting plus per-item lexical and semantic scores.
- Run validation with your own policy and see a summary, coverage metrics and run history.
- Issues are listed errors first, with their evidence linked to the context items they point at.

## Architecture

```mermaid
flowchart LR
    UI["Context Inspector<br/>Next.js 15 · React 19"] -->|REST /api/v1| API["FastAPI"]

    subgraph Backend
        API --> ING["Ingestion<br/>normalize · fingerprint · version"]
        ING --> CH["Chunking"]
        CH --> EMB["Embeddings<br/>deterministic or semantic"]
        EMB --> RET["Hybrid retrieval<br/>→ context package snapshot"]
        RET --> VAL["Validation engine<br/>12 rules · coverage metrics"]
    end

    Backend --> DB[("SQLite or PostgreSQL<br/>SQLAlchemy · Alembic")]
```

| Layer | Technology |
|---|---|
| API | FastAPI, Pydantic v2 |
| Storage | SQLAlchemy 2 and Alembic, with SQLite by default or PostgreSQL 16 through Docker Compose |
| Retrieval | Deterministic or semantic (fastembed, all-MiniLM-L6-v2) embeddings, stored as JSON and scored in Python |
| Frontend | Next.js 15, React 19, TypeScript |
| CI | GitHub Actions |

The Compose file uses the `pgvector/pgvector:pg16` image so the database is ready for vector search, but embeddings are currently stored as JSON and compared in Python. Moving similarity search into pgvector is on the roadmap. Design notes are in [ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md) and [TECHNICAL_DECISIONS.md](docs/architecture/TECHNICAL_DECISIONS.md).

## Quick start

You need Python 3.12 or 3.13 and Node.js 22. Docker is only needed if you want PostgreSQL.

### 1. Backend (SQLite, no setup)

With no `.env` file, the backend uses a local SQLite database (`backend/contextos.db`) and creates the tables on startup.

```bash
git clone https://github.com/MouadAH2003/ContextOS.git
cd ContextOS/backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Check that it's up:

```bash
curl http://127.0.0.1:8000/api/v1/health
# {"status":"ok","app":"ContextOS","environment":"development"}
```

Interactive API docs are at http://127.0.0.1:8000/docs.

### 2. Context Inspector

In a second terminal, from the repository root:

```bash
cd frontend
cp .env.example .env.local         # points the UI at http://127.0.0.1:8000/api/v1
npm install
npm run dev
```

Open http://localhost:3000. The badge in the top bar turns green once the UI reaches the API.

### Optional: PostgreSQL

```bash
# from the repository root
cp .env.example .env               # then set POSTGRES_PASSWORD
docker compose up -d postgres

cd backend
cp ../.env .env                    # the backend reads DATABASE_URL from here
alembic upgrade head               # for an existing database; new ones are created on startup
uvicorn app.main:app --reload --port 8000
```

### Optional: semantic retrieval

```bash
cd backend
pip install -r requirements-semantic.txt
EMBEDDING_PROVIDER=semantic uvicorn app.main:app --reload --port 8000
```

The first start downloads the model (about 90 MB) from the Hugging Face Hub. You can also set `EMBEDDING_PROVIDER` in `backend/.env`.

## Embedding providers

| | `deterministic` (default) | `semantic` |
|---|---|---|
| Matches | Exact words | Meaning, also when the wording differs |
| How | 32-dimension hashed bag of words | `sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, run locally by fastembed |
| Score | 75% word overlap, 25% similarity | 30% word overlap, 70% similarity |
| Needs | Nothing extra | `requirements-semantic.txt` and the model download |
| Good for | Tests, reproducible demos | Real questions |

CI asks both providers eight questions that are worded differently from the documents that answer them. The semantic provider puts the right document first for all eight, the deterministic one for none ([test](backend/tests/test_semantic_retrieval.py)). It is a small set made to show the difference, not a benchmark.

Good to know:

- You can switch at any time. Vectors record which provider made them, and those from another provider are replaced the next time you embed the document or build a package.
- The default model is trained on English and reads the first 256 tokens of a chunk. Set `EMBEDDING_MODEL` to another [model that fastembed supports](https://github.com/qdrant/fastembed), such as `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` for French and other languages. Only the default is tested here.
- Scores run lower than you may expect: in that test, one right answer scored 0.18, just under the default minimum relevance of 0.2.
- The `insufficient_query_term_coverage` rule still compares words, so it can warn about a good match that uses other words.

## Using the API

All endpoints live under `/api/v1`. This walk-through creates a project, ingests two versions of a refund policy that disagree, builds a context package and validates it. It uses [`jq`](https://jqlang.org/) to pick out IDs.

```bash
API=http://127.0.0.1:8000/api/v1

# 1. A project and a source
PROJECT=$(curl -s -X POST $API/projects -H 'Content-Type: application/json' \
  -d '{"name":"support-bot","description":"Refund policy assistant"}' | jq -r .id)

SOURCE=$(curl -s -X POST $API/sources -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PROJECT\",\"name\":\"Policy wiki\",\"source_type\":\"wiki\",\"location\":\"https://wiki.example.com/refunds\"}" | jq -r .id)

# 2. Two documents that make conflicting claims about the same policy
for BODY in 'policy_id: refunds\nrefund_window: 30 days' 'policy_id: refunds\nrefund_window: 14 days'; do
  DOC=$(curl -s -X POST $API/documents -H 'Content-Type: application/json' \
    -d "{\"project_id\":\"$PROJECT\",\"source_id\":\"$SOURCE\",\"title\":\"Refund policy\",\"content_type\":\"text\",\"content\":\"$BODY\",\"source_timestamp\":\"2026-12-01T00:00:00Z\"}" | jq -r .id)
  curl -s -X POST $API/documents/$DOC/chunks -H 'Content-Type: application/json' \
    -d '{"chunk_size":400,"overlap":50}' > /dev/null
  curl -s -X POST $API/documents/$DOC/embeddings > /dev/null
done

# 3. Assemble a context package for a query
PACKAGE=$(curl -s -X POST $API/context-packages -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PROJECT\",\"query\":\"refund window\",\"limit\":5}" | jq -r .id)

# 4. Validate it as of a fixed date, so the result is reproducible
curl -s -X POST $API/context-packages/$PACKAGE/validate -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PROJECT\",\"as_of\":\"2026-12-20T00:00:00Z\"}" \
  | jq '{status, summary, issues: [.issues[] | {severity, rule}]}'
```

The run comes back as `issues_found` with one error and three warnings:

- `structured_claim_contradiction` (error): *Conflicting structured claim for 'refund_window' (subject: policy_id=refunds): '14 days', '30 days'.*
- `stale_source_timestamp` (warning, once per document): both are older than the default 168-hour freshness window.
- `near_duplicate_content` (warning): the two documents are almost identical.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` `POST` | `/projects` | List or create projects |
| `GET` `POST` | `/sources` | List (filter with `?project_id=`) or create sources |
| `GET` `POST` | `/documents` | List (filter with `?project_id=`) or ingest documents |
| `GET` `POST` | `/documents/{document_id}/chunks` | List or rebuild a document's chunks |
| `POST` | `/documents/{document_id}/embeddings` | Embed a document's chunks (safe to repeat) |
| `GET` | `/context-packages?project_id=` | List a project's packages |
| `POST` | `/context-packages` | Assemble and save a package for a query |
| `GET` | `/context-packages/compare?left_id=&right_id=` | Diff two saved packages (optional `&project_id=`) |
| `GET` | `/context-packages/{package_id}` | Inspect a saved package (optional `?project_id=`) |
| `POST` | `/context-packages/{package_id}/replay` | Replay retrieval from a saved package as a new linked snapshot |
| `POST` | `/context-packages/{package_id}/validate` | Run validation, with an optional policy |
| `GET` | `/context-packages/{package_id}/validation-runs` | List a package's validation runs |
| `GET` | `/validation-runs/{run_id}` | Read one validation run |

### End-to-end smoke test

With the API running on `http://127.0.0.1:8000`, this script runs the whole flow against the live server: ingestion, chunk provenance, embedding idempotency, package assembly and inspection, validation runs, replay and comparison, and malformed JSON rejection.

```bash
python scripts/validate_product.py
```

A standalone RAG pre-flight gate example (no LLM or API key needed) is in [`examples/rag_validation_example.py`](examples/rag_validation_example.py).

## MCP server

ContextOS ships a zero-dependency stdio [Model Context Protocol](https://modelcontextprotocol.io/) server (`backend/app/mcp_server.py`) that talks to the running HTTP API (`CONTEXTOS_API_URL`, default `http://127.0.0.1:8000/api/v1`).

Configure it in an MCP client (such as Claude Desktop, Cursor or VS Code):

```json
{
  "mcpServers": {
    "contextos": {
      "command": "python3",
      "args": ["/path/to/ContextOS/backend/app/mcp_server.py"],
      "env": {
        "CONTEXTOS_API_URL": "http://127.0.0.1:8000/api/v1",
        "CONTEXTOS_API_TIMEOUT": "15"
      }
    }
  }
}
```

Use the full path to `mcp_server.py`: the server uses only the Python standard library, so it runs from any folder, and clients such as Claude Desktop don't let you set a working folder. On Windows, use `python` and a JSON path with doubled backslashes, like `C:\\path\\to\\ContextOS\\backend\\app\\mcp_server.py`. If a call takes longer than `CONTEXTOS_API_TIMEOUT` seconds (15 by default) or the API goes away, that tool call returns an error and the server keeps running.

Exposed tools:

| Tool | Purpose |
|---|---|
| `list_projects` | List all projects |
| `list_context_packages` | List saved packages for a project |
| `assemble_context_package` | Retrieve chunks and save a context-package snapshot |
| `inspect_context_package` | Inspect a saved package, scores and provenance |
| `validate_context_package` | Run deterministic validation with an optional policy |
| `replay_context_package` | Replay a saved package as a new linked snapshot |
| `compare_context_packages` | Diff items, rank/score changes, providers and validation issues |

## Validation rules

Validation reads only the saved snapshot, so the same package gives the same result for the same policy and `as_of` date.

| Category | Rule | Severity |
|---|---|---|
| Provenance | `missing_provenance` | error |
| Provenance | `project_mismatch` | error |
| Provenance | `missing_source_uri` | warning |
| Freshness | `missing_source_timestamp` | warning |
| Freshness | `future_source_timestamp` | warning |
| Freshness | `stale_source_timestamp` (older than `max_age_hours`, default 168) | warning |
| Relevance | `low_relevance_score` (below `min_relevance_score`, default 0.2) | warning |
| Duplication | `exact_duplicate_content` | warning |
| Duplication | `near_duplicate_content` (similarity at or above `near_duplicate_threshold`, default 0.8) | warning |
| Contradiction | `structured_claim_contradiction` | error |
| Coverage | `insufficient_query_term_coverage` (below `min_query_coverage`, default 0.5) | warning |
| Completeness | `empty_package` | warning |

Claims are compared when they describe the same subject: the same identifier such as `policy_id`, `customer_id` or `id`, or the same document. The defaults above come from the `VALIDATION_*` settings in [`backend/app/core/config.py`](backend/app/core/config.py) and can be overridden per run in the request body.

## Testing and CI

```bash
cd backend
python -m pytest -q        # runs on SQLite, no database server needed
```

```bash
cd frontend
npm run typecheck
npm run build
```

[GitHub Actions](.github/workflows/ci.yml) runs the backend tests on Python 3.12 and 3.13, a retrieval check with the real embedding model, plus the frontend typecheck and production build, on every push to `main` and every pull request.

## Project structure

```text
ContextOS/
├── backend/
│   ├── app/
│   │   ├── api/routes/      # projects, sources, documents, chunks, retrieval, validation, health
│   │   ├── core/            # settings and database session
│   │   ├── models/          # SQLAlchemy models
│   │   ├── schemas/         # Pydantic request and response models
│   │   ├── services/        # normalization, chunking, embeddings, replay, validation engine
│   │   └── mcp_server.py    # stdio MCP server (stdlib only)
│   ├── migrations/          # Alembic migrations
│   └── tests/               # pytest suite
├── examples/                # RAG integration example
├── frontend/                # Context Inspector (Next.js)
├── scripts/                 # end-to-end smoke test
├── docs/                    # PRD, architecture, roadmap, competitive analysis
└── docker-compose.yml       # PostgreSQL 16 with pgvector
```

## Roadmap

| Phase | Focus | Status |
|---|---|---|
| 1 | Foundation: FastAPI, database, migrations, health checks, tests | ✅ Done |
| 2 | Ingestion: text and JSON normalization, versions, provenance | ✅ Done |
| 3 | Retrieval: chunking, embeddings, hybrid ranking, context packages | ✅ Done |
| 4 | Validation: freshness, duplicates, contradictions, coverage, reports | ✅ Done |
| 5 | Developer experience: Context Inspector, run history, issue views, CI | ✅ Done |
| 6 | Replay and integrations: compare context across runs, MCP server | ✅ Done |
| 7 | Pilot: example datasets, benchmarks against a baseline, user testing | 🔜 Next |

Also planned:
- PDF and PostgreSQL record ingestion (text and JSON today)
- Similarity search in pgvector instead of Python
- Hosted embedding providers, behind the same interface
- UI smoke tests for the Context Inspector

The full plan is in [ROADMAP.md](docs/product/ROADMAP.md).

## Documentation

- [Product requirements](docs/product/PRD.md)
- [Architecture](docs/architecture/ARCHITECTURE.md)
- [Technical decisions](docs/architecture/TECHNICAL_DECISIONS.md)
- [Roadmap](docs/product/ROADMAP.md)
- [Competitive analysis](docs/research/COMPETITIVE_ANALYSIS.md)

## License

[MIT](LICENSE)
