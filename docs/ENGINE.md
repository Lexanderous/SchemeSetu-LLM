# The eligibility engine

How SchemeSetu turns guideline text into rules, decides, asks and explains. This part dates from version 1 and is
unchanged in 2.0; the numbers come from the frozen 18-scheme benchmark (`schemesetu benchmark core compiler`).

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
    M -->|high confidence, full coverage| A[(Approved rules)]
    M -->|low confidence or gaps| R[Human review queue] --> A
    U[Person] <--> I[Info-gain interviewer]
    I --> E[Kleene rule engine]
    A --> E
    E --> P[Verdict + proof + certificate]
    P --> X[Explanation + faithfulness check]
```

## Results

Every number below is produced by `schemesetu evaluate` and written to [`reports/EVALUATION.md`](../reports/EVALUATION.md). The compiler results for Qwen2.5-7B-Instruct are in [`reports/BENCHMARKS.md`](../reports/BENCHMARKS.md).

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

## Certificates

```json
{
  "scheme_id": "ignoaps",
  "rule_digest": "214e6bd994c97411",
  "facts": {"age": 64, "is_bpl": true},
  "verdict": "eligible",
  "certificate_id": "de9fc9bec23f6bcceee8c5c8f4135ab25f3c0f051a6698de6e0155b41452e276"
}
```

A certificate binds the verdict to the exact rule version and to only the facts the rule depends on. A changed fact, a
forged verdict or a rule update all make verification fail. Since 2.0 it also carries a signature made with the server's
secret key, so a certificate this server never issued is recognised too.

## LLM backends

Set `SCHEMESETU_LLM_BACKEND`:

| Value | What it does |
|---|---|
| `none` (default) | Fully offline; pattern compiler only |
| `openai` | Any OpenAI-compatible server: vLLM / TGI serving `Qwen/Qwen2.5-7B-Instruct` (uses `response_format` JSON-schema guided decoding), or the Hugging Face router (`SCHEMESETU_LLM_BASE_URL=https://router.huggingface.co/v1`, `HF_TOKEN`) |
| `transformers` | Loads the model locally with Hugging Face Transformers (`pip install -e ".[llm]"`, optional `SCHEMESETU_LLM_4BIT=1`) |

The compiler prompt carries the ontology and two few-shot rule sets, and never shows the target scheme's own gold rules. Invalid JSON, unknown fields, type errors and non-verbatim quotes are fed back for up to two repair rounds. Three samples (one greedy, two at T = 0.7) give per-condition agreement, and an auditor pass asks the model whether each quote supports its condition. Both become confidence features.

## Running the LLM evaluation

On a machine with a GPU (24 GB is enough for Qwen2.5-7B-Instruct):

```bash
docker compose --profile gpu up -d vllm
```

```bash
SCHEMESETU_LLM_BACKEND=openai SCHEMESETU_LLM_BASE_URL=http://localhost:8000/v1 schemesetu evaluate --llm --out reports
```

This adds the LLM compiler on both corpora, the confidence model refit on its real outputs, LLM-paraphrased explanation faithfulness, and the **plain-RAG** and **long-context** baselines (verdict accuracy, false-eligible rate and explanation faithfulness on the same profiles).

## Limitations

- The guideline texts are simplified paraphrases of public scheme rules written for this project, not official legal text. Real schemes have more conditions (state rules, documents, SECC lists). Always confirm eligibility with the official authority.
- Profiles are synthetic. Accuracy here measures how faithfully compiled rules reproduce the gold rules, not real-world eligibility.
- The symbolic verifier's lexicon is tuned on the dev wording. On the held-out wording it sends 6 of 18 *correct* gold rule sets to review (false alarms). The LLM auditor and self-consistency signals exist to reduce this.
- The pattern compiler and the verifier lexicon were developed on the dev corpus. The held-out corpus was not used to tune the pattern compiler, but the ontology cue lexicon was revised once after inspecting confidence-model errors on the injection set, which includes held-out gold.
