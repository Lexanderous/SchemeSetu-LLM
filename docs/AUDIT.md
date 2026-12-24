# SchemeSetu 2.0: technical audit and roadmap

Audit of the repository at v1.1.0, the baseline for the 2.0 upgrade.

## What v1 contained

| Area | v1 state | 2.0 decision |
|---|---|---|
| Frontend | One vanilla HTML/JS/CSS page with three tabs, no router, no build step | Replace with a typed React app that covers the same three functions plus the new pages |
| Backend | FastAPI, one `app.py`, service object, sync SQLAlchemy | Keep. All v1 endpoints and response fields stay; new routers are added under `/api/v1` |
| Database | PostgreSQL + pgvector or SQLite, tables made with `create_all` | Keep. Add Alembic; an existing v1 database is stamped and upgraded in place |
| Embeddings | LSA, 128 dimensions, hard-wired column type | Keep LSA as the zero-download default; add versioned indexes and bge-m3 |
| Retrieval | Dense cosine only, one chunk per clause, no metadata | Extend to hybrid retrieval with metadata, fusion and reranking |
| LLM | Qwen2.5-7B-Instruct through an OpenAI-compatible server or Transformers | Keep the backend interface; add streaming and a grounded assistant |
| Rule compiler | Pattern and LLM compilers, symbolic verifier, coverage check, confidence triage | Keep unchanged |
| Engine | Kleene three-valued evaluator, proof traces, certificates | Keep unchanged. It remains the only component that decides eligibility |
| Interviewer | Particle posterior with engine lookahead | Keep; now also feeds the saved profile |
| Certificates | SHA-256 digest over the verdict body | Keep the fields; add a keyed signature (see defects) |
| Auth | None for users; optional `X-API-Key` for admin routes | Add accounts, sessions and roles; the API key still works |
| Tests | 28 tests, SQLite and PostgreSQL in CI | Keep all; extend |
| Deployment | Docker, compose, Pyodide static demo on Pages and HF Spaces | Keep all; the demo now runs the full backend in the browser |

## Defects found in v1

1. **Admin routes were open when no token was set.** `SCHEMESETU_ADMIN_TOKEN` unset meant anyone could approve rules. 2.0 fails closed.
2. **The review queue was publicly readable**, including unapproved rules.
3. **Certificates were tamper-evident only by accident.** The digest is not keyed, so anyone could compute a valid one for facts of their choice. Verification re-runs the engine, so a wrong *verdict* was always caught, but not a certificate this server never issued.
4. **CORS defaulted to `*`.**
5. **Schemes had no provenance.** The 18 guideline texts are paraphrases with no source URL, department link or verification date.
6. **No migrations**, so any schema change would have broken existing databases.
7. **The browser demo duplicated the API** in a second hand-written router (`webdemo.py`).

## Constraints that shaped the design

- **The benchmark must stay comparable.** The 18-scheme `dev` and `heldout` corpora are frozen as the benchmark. State schemes live in their own corpus.
- **Everything must run without a GPU, an API key or a model download.** Each neural component has a working local alternative, and the interface says which one is active.
- **One backend.** The demo, Docker image and server run the same FastAPI application.

## Roadmap

1. Schema, migrations, accounts, encryption, background jobs
2. Knowledge engine: ingestion, versioned embeddings, hybrid retrieval, reranking
3. Scheme catalogue with sources, state support and an editorial workflow
4. Assistant, recommendations, document intelligence, application tracker
5. Frontend
6. Benchmarks for retrieval, answers, eligibility, OCR and recommendations
7. Tests, documentation, deployment
