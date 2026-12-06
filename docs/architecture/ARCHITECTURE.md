# Architecture Proposal

## 1. Goal

Design the simplest architecture capable of producing a credible MVP for ContextOS without premature complexity.

The guiding principle is: no infrastructure that is not justified by a validated problem.

---

## 2. MVP Architecture

### Core components

- FastAPI backend
- PostgreSQL with pgvector
- SQLAlchemy + Alembic
- Local ingestion services for PDF, text, JSON, and Postgres records
- Validation engine as a Python module
- Minimal Next.js frontend for context inspection and reports
- Optional external LLM or embedding provider through abstractions

### Why this is the right MVP

This stack is:
- easy to run locally
- familiar to solo founders and AI-assisted engineering teams
- strong for relational data and provenance tracking
- enough to support context inspection, validation, and replay
- still extensible as the product grows

---

## 3. System Flow

1. Data sources
   - PDFs
   - text files
   - JSON files
   - PostgreSQL records

2. Ingestion
   - normalize source files into document records
   - extract metadata and content hashes
   - maintain document versions

3. Chunking and retrieval preparation
   - chunk documents
   - compute embeddings
   - store embeddings in pgvector

4. Context compilation
   - retrieve candidate chunks
   - assemble a context package
   - preserve metadata and provenance

5. Validation
   - verify metadata completeness
   - assess source provenance
   - check freshness and temporal validity
   - identify duplicates and contradictions
   - evaluate relevance and evidence coverage

6. Replay and provenance
   - store versioned context packages
   - record validation outcomes
   - allow comparison across versions

7. API and dashboard
   - expose context inspection and validation endpoints
   - show replay and issue views in a simple UI

---

## 4. MVP vs Long-Term Architecture

### MVP architecture

- modular monolith
- one backend service
- one relational database
- pgvector for retrieval
- files on local filesystem and optional object storage abstraction
- optional external embedding/LLM abstractions
- minimal frontend

### Long-term architecture

- potentially more polished multi-service platform
- graph database or knowledge graph layer for complex relationship modeling
- object storage and warehouse integration for larger datasets
- enterprise connector layer
- MCP and framework integrations
- analytics layer for historical trend analysis
- optional private deployment and enterprise governance services

The long-term architecture should be introduced only when specific requirements justify it.

---

## 5. Domain Model

The initial domain model should include:

- organizations
- users
- projects
- sources
- documents
- document_versions
- document_chunks
- embeddings
- entities
- entity_relationships
- facts
- fact_sources
- context_packages
- context_items
- validation_runs
- validation_issues
- replay_sessions
- audit_events

### Important design principle

The system must keep historical evidence and version history, never overwriting the source truth of prior facts.

---

## 6. Key Architectural Decisions

### A. Use a modular monolith, not microservices
Reasons:
- lower operational complexity
- easier local development
- simpler migrations and testing
- enough initial scale for a credible MVP

### B. Use SQL relational storage first
Reasons:
- provenance, versioning, and temporal records work naturally in SQL
- schema and migrations are easier to reason about
- easier project isolation and audit trail

### C. Add pgvector only for retrieval support
Reasons:
- supports hybrid retrieval and similarity matching
- simple for initial dev
- present in required stack

### D. Keep LLM provider abstraction thin and optional
Reasons:
- external LLM calls should be replaceable in tests
- the product should not depend on one provider
- optional semantics for evidence comparison and issue generation

### E. Validation engine must be a separate Python module
Reasons:
- independent logic is easier to test and evolve
- deterministic checks and AI-assisted checks can be cleanly separated
- support for explainable outputs and issue remediation

---

## 7. Validation Engine Architecture

The validation engine should have a dedicated pipeline:

1. receive context package
2. normalize context items
3. verify required metadata
4. check provenance completeness
5. process timestamps and freshness policies
6. detect duplicate information
7. detect contradictory structured facts
8. evaluate evidence coverage
9. evaluate task/prompt relevance
10. compute transparent metrics
11. emit a validation report

### Separation of concerns

- Deterministic validation: schema checks, freshness checks, duplicates, contradiction rules
- Statistical evaluation: relevance, redundancy, token efficiency
- LLM-assisted semantic analysis: high-level comparisons and issue explanations

This avoids relying on opaque “AI verdicts” for critical integrity checks.

---

## 8. Security and Reliability Boundaries

- environment variables for all secrets
- no hardcoded API keys
- project-scoped authorization
- untrusted document handling
- rejection or sandboxing of executable content in uploaded files
- safe logging patterns
- explicit retention policies
- strict input validation and file-type controls

---

## 9. Development Constraints on a Laptop

The architecture is feasible on an 8–16 GB RAM laptop because:

- local services can be limited to FastAPI + PostgreSQL + frontend
- the initial dataset is small
- ingestion workloads are steady-state and not continuous
- external embeddings and model calls are optional
- Docker Compose can stay lightweight

### Local vs external

Run locally:
- backend service
- PostgreSQL
- frontend dev environment
- validation logic

Externalize when useful:
- hosted LLM provider
- hosted embedding provider
- object storage
- analytics or search stack if warranted later

---

## 10. Recommended Initial Repository Structure

This is the repository structure to keep as a target before implementation begins:

```
contextos/
├── docs/
│   ├── architecture/
│   ├── decisions/
│   ├── product/
│   └── research/
├── examples/
├── scripts/
├── README.md
├── LICENSE
└── .gitignore
```

This is deliberately minimal while the product definition and roadmap are still being validated.

---

## 11. Decision

The simplest architecture that can win is not the most feature-rich one. It is the architecture that can:

- ingest a context package
- trace evidence and provenance
- detect contradictions and stale information
- replay and compare versions
- explain issues clearly to a developer

This is the architecture ContextOS should build first.
