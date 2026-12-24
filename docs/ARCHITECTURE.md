# Architecture

One FastAPI application serves the interface, the API and the background work. The same application runs in Docker, on a
laptop with SQLite, and inside a browser tab in the public demo.

```mermaid
flowchart TB
    subgraph client[Interface: React, TypeScript, five languages]
        UI[Pages] --> T{Transport}
    end
    T -->|HTTPS| API
    T -->|demo: ASGI call in the same tab| API
    subgraph server[FastAPI application]
        API[Routes, sessions, roles, rate limits] --> SVC[Service layer]
        SVC --> ENG[Rule engine<br/>three-valued, proofs, certificates]
        SVC --> REC[Recommendations]
        SVC --> INT[Interviewer]
        SVC --> AST[Assistant]
        SVC --> DOC[Documents]
        SVC --> TRK[Applications and reminders]
        SVC --> CAT[Catalogue workflow]
        AST --> RET[Hybrid retrieval]
        AST -->|verdicts only from here| ENG
        REC --> ENG
        CAT --> KB[Knowledge base]
        RET --> KB
    end
    KB --> DB[(PostgreSQL + pgvector<br/>or SQLite)]
    TRK --> DB
    DOC --> FS[(Encrypted files)]
    AST -.optional.-> LLM[Qwen2.5-7B-Instruct<br/>any OpenAI-compatible server]
```

## The rule that shapes everything

**Only the rule engine decides eligibility.** The assistant, the recommendations and the document reader can propose facts
and look things up. A verdict always comes from evaluating a rule on facts the person entered or confirmed. When a fact is
missing and could change the result, the verdict is "more information needed".

## Five kinds of information, kept apart

The interface and the API label where each statement comes from:

| Kind | Example | Where it comes from |
|---|---|---|
| Official source text | "The applicant must be a widow [3.1]" | Catalogue clause with a link and a check date |
| Rule verdict | "You may qualify" | Rule engine, with proof and certificate |
| Generated wording | An answer written by a language model | Shown only with citations, after the answer check |
| What you told us | Age 58 | Entered by the person or confirmed from a document |
| Read from a document | Annual income Rs 84,000 | OCR proposal, unused until confirmed |

## A question to the assistant

```mermaid
sequenceDiagram
    participant P as Person
    participant A as Assistant
    participant R as Retrieval
    participant M as Language model (optional)
    participant E as Rule engine
    P->>A: Question in any of five languages
    A->>A: Find stated facts, detect prompt injection
    alt asks what they can get
        A->>E: Evaluate every scheme on saved and stated facts
        E-->>P: Verdict cards, nothing saved without consent
    else asks about a scheme
        A->>R: Expanded query
        R->>R: Dense + keyword search, rank fusion, reranking, deduplication
        R-->>A: Clauses, or "not supported"
        alt supported
            A->>M: Clauses inside a random fence, as data
            M-->>A: Draft with citations
            A->>A: Drop sentences with unknown figures or citations
            A-->>P: Answer with clause links and conflict or outdated notes
        else not supported
            A-->>P: Says it does not know, and what to try
        end
    end
```

Without a language model the assistant quotes the clauses themselves. That is the default and what the public demo does.

## Knowledge base

Sources (catalogue pages, uploaded PDF, HTML, text or scanned pages, fetched official pages) are parsed into blocks, split
by clause, table or paragraph, and stored with scheme, state, language, section role, page, reliability and dates. Uploaded
sources start as drafts and are only searched after a reviewer publishes them.

Embeddings are versioned. Changing the model builds a second index next to the active one and switches in one transaction,
so search never mixes vectors from two models and never goes down. Keyword search keeps working during the rebuild.

| Step | Default, no download | With models (`schemesetu models pull`) |
|---|---|---|
| Dense vectors | LSA, 128 dimensions | bge-m3, 1024 dimensions, int8 ONNX on the CPU |
| Keyword search | BM25 on SQLite, full-text search on PostgreSQL | the same |
| Reranking | Lexical scorer | bge-reranker-v2-m3, int8 ONNX on the CPU |

## Documents

Upload, type and size checks, encryption at rest, text layer or Tesseract OCR, field extraction with a confidence per
field, then a review screen. Values reach the profile only when the person confirms them. A page that looks like an Aadhaar
card is not stored; Aadhaar and PAN numbers found in other documents are masked before anything is saved.

## Data model

Alembic migrations are in `schemesetu/db/migrations`. `0001` is the version 1 schema and `0002` adds the platform.
Existing version 1 databases are stamped and upgraded in place at start-up, with their rows kept.

| Group | Tables |
|---|---|
| Accounts | users, sessions, profiles, security events |
| Catalogue | schemes, revisions, rule versions |
| Knowledge | sources, chunks, embedding indexes, embeddings |
| Assistant | conversations, messages |
| Documents | documents, encrypted file bytes (demo only) |
| Applications | applications, events, checklist items, reminders |
| Operations | jobs, analytics events, eligibility audit |

Profiles, chat messages, notes, file names and document fields are encrypted columns.

## Package layout

```
schemesetu/
  api/            routes, sessions, service layer, built interface (api/static, not in git)
  engine/ dsl/    three-valued evaluator, rule language, proofs, certificates
  extraction/     rule compilers, verifier, confidence model (docs/ENGINE.md)
  questioning/    which question to ask next
  knowledge/      parsing, chunking, versioned indexes, query analysis, retrieval, reranking
  assistant/      guard rails, fact detection, answers
  documents/      OCR, field extraction, encrypted storage
  recommend.py  catalog.py  tracker.py  analytics.py  accounts.py  security.py  jobs.py
  benchmarks/     every published number
  webdemo.py      runs the application inside a browser tab
web/              React interface, component tests, five language files
data/catalog/     26 scheme entries with sources, rules and guideline clauses
benchmarks/       questions, personas, specimen documents, recorded model output
```
