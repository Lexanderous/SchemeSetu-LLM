# SchemeSetu

**Find the Indian welfare schemes you can claim, and see the rule behind every answer.**

[![CI](https://github.com/Lexanderous/schemesetu-llm/actions/workflows/ci.yml/badge.svg)](https://github.com/Lexanderous/schemesetu-llm/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/Lexanderous/schemesetu-llm)](https://github.com/Lexanderous/schemesetu-llm/releases/latest) [![Demo](https://img.shields.io/badge/demo-Hugging%20Face%20Space-blue)](https://lexanderous-schemesetu.hf.space) [![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE) ![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)

**Try it:** [lexanderous.github.io/SchemeSetu-LLM](https://lexanderous.github.io/SchemeSetu-LLM/) or the [Hugging Face Space](https://lexanderous-schemesetu.hf.space). The demo runs the complete application inside your browser tab, so the first visit takes up to a minute to load and nothing you enter leaves the tab.

![Landing page](docs/images/landing.png)

A person answers a few questions once. SchemeSetu checks 23 open central and West Bengal schemes, says which ones they may qualify for, what is still missing, which papers to collect and where to apply. It works in English, Hindi, Bengali, Tamil and Telugu.

The language model never decides eligibility. Every verdict comes from typed rules and a deterministic three-valued engine that answers **may qualify**, **does not qualify** or **more information needed**, with a proof whose every step quotes the clause it rests on.

## What it does

| | |
|---|---|
| **Matches** | Ranks schemes by verdict, benefit and the person's situation, and says why each one is shown |
| **Asks well** | Picks the question that settles the most schemes next: about 12 questions instead of a 21-field form |
| **Answers questions** | Finds the clause with hybrid search, cites it, points out conflicts and says so when it does not know |
| **Reads certificates** | Reads income, caste, disability, birth and other certificates in English, Hindi and Bengali. The person confirms every value before it is used |
| **Explains** | Draws each verdict as a bridge: solid spans are met conditions, hatched spans are not met, hollow spans are unknown |
| **Helps apply** | Steps, document checklist, reminders and a private application tracker. It is not connected to any government system |
| **Keeps the catalogue honest** | Every entry has its sources and a check date. Changes go through draft, review and approval |

![A verdict drawn as a bridge, with the clause behind each condition](docs/images/proof.png)

| Assistant with citations | Checking what was read from a certificate |
|---|---|
| ![Assistant](docs/images/assistant.png) | ![Document review](docs/images/document.png) |

| Dashboard | On a phone, in Bengali |
|---|---|
| ![Dashboard](docs/images/dashboard.png) | ![Phone](docs/images/phone.png) |

## How it fits together

```mermaid
flowchart LR
    P[Person] --> UI[React interface]
    UI --> API[FastAPI]
    API --> E[Rule engine<br/>verdict, proof, certificate]
    API --> A[Assistant]
    A --> R[Hybrid search<br/>dense + keyword + reranking]
    A -.optional.-> L[Qwen2.5-7B-Instruct]
    A -->|asks for verdicts| E
    API --> D[Document reader<br/>Tesseract, encrypted storage]
    D -->|confirmed values only| E
    R --> DB[(PostgreSQL + pgvector<br/>or SQLite)]
    API --> DB
```

More in [Architecture](docs/ARCHITECTURE.md), [the eligibility engine](docs/ENGINE.md), [Security and privacy](docs/SECURITY.md) and [API](docs/API.md).

## Measured results

All numbers come from `schemesetu benchmark`. The full tables, datasets and limits are in [reports/BENCHMARKS.md](reports/BENCHMARKS.md) and in the admin console of the demo.

| Question | Result |
|---|---|
| Do verdicts match the guidelines, even with answers missing? | 34,500 decisions on 1,500 synthetic people all agree with a second implementation, written separately from the clauses by the same author. Treating a missing answer as "no", as a plain form does, gets 6% of the incomplete cases wrong |
| Does the assistant find the right answer? | 86% of 72 questions with bge-m3, 67% with the search that needs no download. It declined 14 of 14 and 12 of 14 off-topic questions |
| Does a language model answer better? | On 21 questions Qwen2.5-7B-Instruct and plain quoting with bge-m3 were both right 20 times. The model is more to the point: 86% of its citations are relevant, against 64% |
| Can Qwen turn guidelines into rules? | On 18 unseen documents, F1 0.78 against 0.49 for the pattern compiler. 9 of the 11 rule sets that passed the automatic checks were exactly right, so a person should still look |
| How much must be corrected after reading a certificate? | 2% of fields on clean scans and 2% on simulated phone photos, from 10 rendered specimens. Real certificates with stamps and handwriting will be harder |
| Are recommendations in a sensible order? | NDCG 0.99 on 16 described people, against 0.45 for alphabetical order. The same author wrote the ranking and the expected answers, so read this as a consistency check |

**Search, step by step** (NDCG@5 on the 72 questions, higher is better):

| Pipeline | English | Hindi | Bengali | Tamil | Telugu | All | Median time |
|---|---|---|---|---|---|---|---|
| Version 1 search | 0.68 | 0.15 | 0.35 | 0.32 | 0.21 | 0.49 | 4 ms |
| Default: hybrid, query expansion, lexical reranking | 0.71 | 0.40 | 0.47 | 0.52 | 0.22 | 0.57 | 4 ms |
| bge-m3 vectors only | 0.87 | 0.81 | 0.90 | 0.87 | 0.84 | 0.86 | 25 ms |
| bge-m3, hybrid, without reranking | 0.82 | 0.60 | 0.80 | 0.75 | 0.57 | 0.76 | 28 ms |
| bge-m3, hybrid, with reranking | 0.89 | 0.83 | 0.91 | 0.83 | 0.75 | 0.87 | 898 ms |

With bge-m3, keyword search hurts the ranking and the reranker only makes up for it. The reranker still earns its time by telling answerable from unanswerable questions, which vectors alone cannot do here.

## Run it

With Docker:

```bash
docker run -p 7860:7860 -v schemesetu:/data ghcr.io/lexanderous/schemesetu-llm:latest
```

Then open http://localhost:7860. From source, with Python 3.11+, Node.js 22 and Tesseract:

```bash
make install web
```

```bash
schemesetu serve --port 8000
```

[Installing and deploying](docs/DEPLOYMENT.md) covers PostgreSQL, the search models, language models, all settings and the browser demo. Useful commands:

| Command | Purpose |
|---|---|
| `schemesetu serve` | Run the application |
| `schemesetu create-admin <email>` | Make an administrator |
| `schemesetu models pull` | Download bge-m3 and its reranker |
| `schemesetu benchmark [name]` | Reproduce the results above |
| `echo '{"age": 67, "is_bpl": true}' \| schemesetu check -` | Check a profile on the command line |
| `make test test-web lint` | Tests and style checks |

## Known limits

[What 2.0 does, and what it does not](docs/FEATURES.md) lists every feature with its status. The most important limits:

- **This is not an official service.** Entries are summaries written from official pages, press releases and, where those could not be read, reporting. Eleven are marked for a human check. Always confirm with the department before relying on a result.
- **West Bengal is the only State covered** besides the central schemes.
- **Translations have not been reviewed by native speakers**, and scheme texts are in English in every language.
- **The benchmarks are small and written by the project's author.** No real applicant or welfare officer has tested it yet.
- **A cited answer can still be wrong.** In one recorded case the language model used a clause of one scheme to answer about another. The automatic check looks for invented figures and citations, and cannot see that.
- **Without the model downloads, questions in Indian languages find the right clause much less often.** The browser demo is in this mode.

## License

MIT
