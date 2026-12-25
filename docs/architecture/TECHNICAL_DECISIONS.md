# Technical Decisions

## 1. Decision Summary

The core technical strategy is to build a focused, explainable context integrity system with a modular monolith and a strict MVP scope.

We are not building a general-purpose AI platform in phase one.
We are building a trusted context inspection and validation system for AI applications.

---

## 2. Architecture Decisions

### Decision 1: Use Python + FastAPI + SQLAlchemy + PostgreSQL

Reasoning:
- Python is strong for AI and data engineering teams
- FastAPI is a clean and modern API framework
- SQLAlchemy gives strong model and migration support
- PostgreSQL provides transaction safety, relational integrity, and pgvector support

### Decision 2: Use pgvector as the retrieval layer for the MVP

Reasoning:
- similarity search is needed
- vector retrieval in PostgreSQL is a low-friction addition
- it fits the small-scale, local-first bootstrapping strategy

### Decision 3: Separate validation logic into a dedicated Python module

Reasoning:
- easier testing
- clearer issue generation
- avoids coupling validation to API logic
- supports deterministic + semantic evaluation separation

### Decision 4: Keep AI providers abstract and optional

Reasoning:
- prevents vendor lock-in
- supports testing with mock providers
- avoids dependency on a single model provider in core architecture

### Decision 5: Keep temporal semantics explicit

Reasoning:
- stale facts are a primary reliability problem
- a naive “latest record wins” policy is often wrong in agent systems
- valid time and observation time must remain distinct

### Decision 6: Favor project-scoped data boundaries

Reasoning:
- enterprise AI systems require isolation and security by default
- this reduces data leakage risk and supports multi-team work

### Decision 7: Build a minimal frontend, not a broad product surface

Reasoning:
- the context inspector is the critical interface
- broad dashboard complexity is not required for MVP
- focus should stay on the core product claim

### Decision 8: Offer semantic embeddings from a local model, off by default

Reasoning:
- word matching misses answers that use other words than the question
- a local model fits the local-first strategy: no API key, and no text leaves the machine
- the deterministic provider stays the default, so tests and demos need no download
- fastembed runs on ONNX Runtime, which avoids installing PyTorch
- all-MiniLM-L6-v2 is small (about 90 MB) and tends to score unrelated texts close to zero, which the minimum relevance rule relies on

Trade-offs:
- the default model is trained on English and reads the first 256 tokens of a chunk
- the 70/30 weights are a starting point, checked on a small set of questions, not a tuned value
- vectors are still compared in Python, which will be slow for large projects until pgvector does the search

---

## 3. Rejected Options

### Microservices from day one
Rejected because:
- operational overhead is too high for a local founder environment
- it creates unnecessary deployment and coordination complexity
- the system’s complexity is still in the product definition stage

### Neo4j or general graph-first architecture
Rejected because:
- the initial problem is not yet graph-complex enough to justify it
- most value in the MVP comes from provenance, freshness, and validation
- SQL + pgvector is simpler and more maintainable

### All-in-one “AI memory + graph + agent platform” approach
Rejected because:
- it expands scope too early
- it blurs the product boundary between memory, observability, and validation
- it makes the MVP hard to validate with users

---

## 4. Risk and Mitigation

### Risk: confusion with existing observability platforms
Mitigation:
- anchor product around context integrity and provenance, not generic tracing

### Risk: too much product complexity too early
Mitigation:
- keep MVP to context inspection, provenance, freshness, contradiction, replay

### Risk: reliance on LLM judgments without evidence
Mitigation:
- enforce deterministic validation first
- use LLM output only as a secondary, explainable signal

### Risk: trust and compliance concerns
Mitigation:
- keep model data handling explicit, scoped, and auditable
- enforce retention and access policies from the start

---

## 5. Product/Engineering Alignment

This architecture aligns with the product promise:

- Context is inspectable
- Context is explainable
- Context is replayable
- Context is verifiable

That is the core technical foundation for a credible product.

---

## 6. Recommendation

Proceed with the MVP architecture as described and do not expand the stack until the product is validated with real users and concrete requirements emerge.
