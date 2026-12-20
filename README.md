# SchemeSetu

**A neuro-symbolic LLM assistant for verifiable welfare-scheme eligibility.**

[![CI](https://github.com/Lexanderous/schemesetu-neuro-symbolic-llm-project/actions/workflows/ci.yml/badge.svg)](https://github.com/Lexanderous/schemesetu-neuro-symbolic-llm-project/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/Lexanderous/schemesetu-neuro-symbolic-llm-project)](https://github.com/Lexanderous/schemesetu-neuro-symbolic-llm-project/releases/latest) [![Hugging Face Space](https://img.shields.io/badge/demo-Hugging%20Face%20Space-blue)](https://lexanderous-schemesetu.hf.space) [![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE) ![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)

**Live demo:** https://lexanderous-schemesetu.hf.space (Hugging Face Space) and https://lexanderous.github.io/schemesetu-neuro-symbolic-llm-project/ (GitHub Pages). Both run the engine entirely in your browser; the first load takes 10 to 20 seconds. **Releases:** [latest](https://github.com/Lexanderous/schemesetu-neuro-symbolic-llm-project/releases/latest)

SchemeSetu turns the eligibility guidelines of 18 Indian welfare schemes (PM-KISAN, Ayushman Bharat PM-JAY, PMAY-G/U, Ujjwala, Atal Pension, NSAP pensions, Stand-Up India, MGNREGA and more) into typed, source-cited rules. A deterministic engine evaluates those rules and returns **eligible**, **not eligible** or **needs more information**. Every verdict comes with a proof tree whose leaves quote the guideline clause they rest on, and with a certificate that anyone can re-verify.

The LLM never decides eligibility. It compiles text into rules, and every rule it writes is checked symbolically, scored by a confidence model and, when in doubt, sent to a human reviewer before it can affect a verdict.

![Adaptive interview](docs/screenshot-interview.png)

## Why neuro-symbolic

Asking an LLM "am I eligible?" directly is fluent but unaccountable. It can invent thresholds, mix up schemes, and say "eligible" when a required fact was never given. SchemeSetu splits the problem:

| Stage | Component | Neural or symbolic |
|---|---|---|
| Read guidelines | Rule compiler: Qwen2.5-7B-Instruct with JSON-schema constrained decoding, repair loop, self-consistency | LLM |
| Check the compiler | Verifier: verbatim-citation check, number grounding (lakh/crore aware), range direction, polarity, ontology types, clause coverage; plus an LLM auditor pass | Symbolic + LLM |
| Decide what needs a human | Confidence model: logistic regression on verifier features, calibrated for 95% auto-accept precision | Statistical |
| Decide eligibility | Three-valued (Kleene) rule engine with proof traces and certificates | Symbolic |
| Ask the user | Adaptive interviewer: particle posterior plus expected-information-gain lookahead | Probabilistic |
| Explain | Template explanations from the proof, optional LLM paraphrase, checked by a faithfulness checker | Symbolic + LLM |

```mermaid
flowchart LR
    G[Guideline text] --> C[LLM rule compiler<br/>schema-constrained]
    C --> V[Symbolic verifier<br/>+ LLM auditor]
    V --> M[Confidence model]
    M -->|high confidence, full coverage| A[(Approved rules<br/>PostgreSQL)]
    M -->|low confidence or gaps| R[Human review queue] --> A
    U[User] <--> I[Info-gain interviewer]
    I --> E[Kleene rule engine]
    A --> E
    E --> P[Verdict + proof + certificate]
    P --> X[Explanation + faithfulness check]
    G --> S[(pgvector chunk index)] --> Q[Semantic search / RAG baseline]
```

## Results

Every number below is produced by `schemesetu evaluate` and written to [`reports/EVALUATION.md`](reports/EVALUATION.md). The committed report is an **offline run** (no GPU), so the LLM compiler and the LLM baselines are not included in it. See [Running the LLM evaluation](#running-the-llm-evaluation).

**Rule compilation and end-to-end verdicts** (300 held-out synthetic profiles x 18 schemes = 5,400 decisions; about 35% of profiles have 1 to 3 answers withheld to exercise "needs more information"):

| Compiler | Guideline wording | Rule F1 | Verdict accuracy (raw) | False-eligible (raw) | Accuracy with triage | False-eligible with triage |
|---|---|---|---|---|---|---|
| Pattern (non-neural baseline) | dev (wording it was written for) | 0.968 | 99.0% | 0.0% | 99.0% | 0.0% |
| Pattern (non-neural baseline) | **held-out paraphrase** | 0.488 | 52.7% | 23.1% | 100.0% | 0.0% |

The held-out corpus rewrites all 18 guidelines with different wording, headings and structure. The symbolic compiler collapses on it (recall 0.33), which is the motivation for the LLM compiler. Triage catches every broken rule set: the coverage check flags requirements that were silently dropped, the confidence model flags wrong ones, and the false-eligible rate returns to zero once flagged sets are reviewed.

**Confidence model** (leave-one-scheme-out cross-validation, 896 conditions from synthetic error injection: shifted thresholds, flipped operators, swapped fields, flipped polarity, benefit-section citations, fabricated quotes): AUROC **0.983**; at the calibrated threshold it auto-accepts conditions with **95.2%** precision and catches **99.2%** of injected errors.

**Adaptive interview** (200 simulated applicants, questions until every scheme is decided):

| Strategy | Mean questions |
|---|---|
| Static form (every field any rule uses) | 21 |
| Fixed order with early stopping | 12.5 |
| Entropy reduction only | 13.3 |
| **Expected information gain with engine lookahead** | **12.0** |
| Oracle that knows the answers (reference) | 11.5 |

That is **43% fewer questions than a static intake form**. Against a fixed-order intake that already stops early the gain is small (4%), because the oracle shows little headroom left: it closes about half of the remaining gap. Final verdicts always equal those computed from the full profile.

**Explanation faithfulness:** template explanations generated from the proof are 100% faithful by the checker (n = 5,400). The checker flags a stated verdict that contradicts the engine, citations to clauses outside the deciding rule, and numbers that are neither rule thresholds, profile facts nor cited figures. It scores LLM paraphrases and baseline outputs the same way.

## Quick start

```bash
pip install -e ".[dev]"
```

```bash
schemesetu serve --port 8000
```

Open http://localhost:8000 for the UI and http://localhost:8000/docs for the OpenAPI docs. With no `DATABASE_URL` it uses SQLite; set `DATABASE_URL=postgresql://...` to use PostgreSQL with pgvector.

Full stack with PostgreSQL + pgvector:

```bash
docker compose up --build
```

With a GPU, also serve Qwen2.5-7B-Instruct through vLLM and enable the LLM compiler:

```bash
SCHEMESETU_LLM_BACKEND=openai docker compose --profile gpu up --build
```

Command line:

```bash
echo '{"age": 67, "gender": "female", "marital_status": "widowed", "is_bpl": true}' | schemesetu check -
```

```bash
schemesetu extract --extractor pattern --corpus heldout
```

```bash
schemesetu evaluate --out reports
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/eligibility` | Verdicts, explanations, proof traces and certificates for a (partial) profile |
| POST | `/api/v1/certificates/verify` | Re-check a certificate against the current rule version |
| POST | `/api/v1/interview` | Start an adaptive interview session |
| POST | `/api/v1/interview/{id}/answer` | Answer the current question; returns the next one plus live verdicts |
| GET | `/api/v1/search?q=` | Semantic search over guideline clauses (pgvector HNSW on PostgreSQL) |
| POST | `/api/v1/extract` | Compile a scheme (or new guideline text) into a candidate rule set (admin) |
| GET / POST | `/api/v1/review`, `/api/v1/review/{id}` | Human review queue; approving hot-swaps the active rules (admin) |
| GET | `/healthz`, `/readyz`, `/metrics` | Liveness, readiness, Prometheus metrics |

Example certificate:

```json
{
  "scheme_id": "ignoaps",
  "rule_digest": "214e6bd994c97411",
  "facts": {"age": 64, "is_bpl": true},
  "verdict": "eligible",
  "certificate_id": "de9fc9bec23f6bcceee8c5c8f4135ab25f3c0f051a6698de6e0155b41452e276"
}
```

The certificate binds the verdict to the exact rule version and to only the facts the rule depends on. A changed fact, a forged verdict or a rule update all make verification fail.

![Proof and certificate](docs/screenshot-proof.png)

## LLM backends

Set `SCHEMESETU_LLM_BACKEND`:

| Value | What it does |
|---|---|
| `none` (default) | Fully offline; pattern compiler only |
| `openai` | Any OpenAI-compatible server: vLLM / TGI serving `Qwen/Qwen2.5-7B-Instruct` (uses `response_format` JSON-schema guided decoding), or the Hugging Face router (`SCHEMESETU_LLM_BASE_URL=https://router.huggingface.co/v1`, `HF_TOKEN`) |
| `transformers` | Loads the model locally with Hugging Face Transformers (`pip install -e ".[llm]"`, optional `SCHEMESETU_LLM_4BIT=1`) |

The compiler prompt carries the ontology and two few-shot rule sets, and never shows the target scheme's own gold rules. Invalid JSON, unknown fields, type errors and non-verbatim quotes are fed back for up to two repair rounds. Three samples (one greedy, two at T = 0.7) give per-condition agreement, and an auditor pass asks the model whether each quote supports its condition. Both become confidence features.

## Running the LLM evaluation

On a machine with a GPU (24 GB is enough for Qwen2.5-7B-Instruct in bf16):

```bash
docker compose --profile gpu up -d vllm
```

```bash
SCHEMESETU_LLM_BACKEND=openai SCHEMESETU_LLM_BASE_URL=http://localhost:8000/v1 schemesetu evaluate --llm --out reports
```

This adds the LLM compiler on both corpora, the confidence model refit on its real outputs, LLM-paraphrased explanation faithfulness, and the **plain-RAG** and **long-context** baselines (verdict accuracy, false-eligible rate and explanation faithfulness on the same profiles).

## Project layout

```
schemesetu/
  ontology.py          21 typed profile fields (+ derived monthly income), questions, lexical cues
  dsl/                 rule DSL: condition / all / any / not with citations; JSON schema for decoding
  engine/              Kleene evaluator, proof traces, certificates
  corpus.py            guideline parsing, section roles, chunking
  extraction/          pattern compiler, LLM compiler, prompts, verifier, confidence model, pipeline
  questioning/         information-gain interviewer
  explain/             proof-based explanations and faithfulness checker
  retrieval/           LSA embeddings (or sentence-transformers) and vector search
  baselines/           plain-RAG and long-context LLM baselines
  synth/               synthetic applicant population (11 archetypes, correlated attributes)
  evaluation/          metrics and the evaluation harness
  db/                  SQLAlchemy models, pgvector store, rule versioning, audit log
  api/                 FastAPI app, service layer, static web UI
data/
  guidelines/          18 guideline documents (development wording)
  guidelines_heldout/  the same 18 schemes reworded, used only for testing
  rules/gold*/         hand-authored gold rules; every quote is checked to be verbatim
```

## Deployment

**Hugging Face Spaces (live demo).** The `Deploy to Hugging Face Spaces` workflow runs on every push to `main`. By default it publishes a free **static Space** in which the whole app runs in the visitor's browser with [Pyodide](https://pyodide.org): the rule engine, adaptive interview, explanations, certificates, semantic search and the pattern compiler, with no server and no data leaving the page. Build it locally with `python scripts/build_static_demo.py --out dist/static-demo`, then serve that folder with any static file server.

One-time setup in GitHub (Settings, Secrets and variables, Actions):

1. Add the secret `HF_TOKEN`: a Hugging Face access token with write permission.
2. Optional variables: `HF_SPACE` (default `<token owner>/schemesetu`) and `HF_SPACE_SDK`. Set `HF_SPACE_SDK=docker` to deploy the full FastAPI server instead; Hugging Face requires a PRO subscription for Docker Spaces on cpu-basic.

The workflow creates the Space if it is missing, uploads the build and waits until it is running. Its log is also pushed to the `deploy-status` branch for troubleshooting. Optional Docker Space settings are listed in [`deploy/huggingface/README.md`](deploy/huggingface/README.md).

**GitHub Pages.** The `Deploy demo to GitHub Pages` workflow publishes the same in-browser demo on every push to `main` once Pages is enabled (Settings, Pages, Source: GitHub Actions). Until then it skips itself.

**GitHub Container Registry.** The `Publish Docker image` workflow builds the image on every push to `main` and on version tags, and publishes it as `ghcr.io/lexanderous/schemesetu-neuro-symbolic-llm-project:latest` (plus `sha-<commit>` and `vX.Y.Z` tags). Run it anywhere:

```bash
docker run -p 7860:7860 ghcr.io/lexanderous/schemesetu-neuro-symbolic-llm-project:latest
```

**Docker / compose.** Multi-stage image, non-root user, healthcheck, SQLite by default and PostgreSQL via `DATABASE_URL`. `docker compose up --build` runs the API with PostgreSQL + pgvector.

**Releases.** To publish a release, bump `version` in `pyproject.toml`, add notes at `docs/releases/v<version>.md` and push to `main`. The `Release` workflow runs the tests and a fresh evaluation, creates the tag and GitHub Release (source bundle and evaluation report attached) and publishes `ghcr.io/lexanderous/schemesetu-neuro-symbolic-llm-project:v<version>`.

**CI.** Lint, tests on SQLite and on PostgreSQL + pgvector, gold-rule reproducibility, a full evaluation run uploaded as an artifact, and a Docker build with smoke test.

## Limitations

- The guideline texts are simplified paraphrases of public scheme rules written for this project, not official legal text. Real schemes have more conditions (state rules, documents, SECC lists). Always confirm eligibility with the official authority.
- Profiles are synthetic. Accuracy here measures how faithfully compiled rules reproduce the gold rules, not real-world eligibility.
- The symbolic verifier's lexicon is tuned on the dev wording. On the held-out wording it sends 6 of 18 *correct* gold rule sets to review (false alarms). The LLM auditor and self-consistency signals exist to reduce this.
- The pattern compiler and the verifier lexicon were developed on the dev corpus. The held-out corpus was not used to tune the pattern compiler, but the ontology cue lexicon was revised once after inspecting confidence-model errors on the injection set, which includes held-out gold.

## License

MIT
