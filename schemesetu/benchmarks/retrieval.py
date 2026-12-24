"""Which passages are found, step by step: from the v1 search to the full pipeline."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from schemesetu.benchmarks.common import load, mean, percentile, report, service, table
from schemesetu.knowledge.retrieval import Filters, RetrievalConfig

K = 5
STEPS = [
    ("Dense only (v1 search)", RetrievalConfig(sparse=False, expand=False, rerank=False, k=K)),
    ("Keyword only (BM25)", RetrievalConfig(dense=False, expand=False, rerank=False, k=K)),
    ("Hybrid", RetrievalConfig(expand=False, rerank=False, k=K)),
    ("Hybrid + query expansion", RetrievalConfig(rerank=False, k=K)),
    ("Hybrid + expansion + reranking", RetrievalConfig(k=K)),
]


def score(ranked: list[bool], relevant: int) -> dict[str, float]:
    """Metrics for one question. `ranked` says for each returned passage whether it is relevant."""
    first = next((i for i, ok in enumerate(ranked) if ok), None)
    gain = sum(1 / math.log2(i + 2) for i, ok in enumerate(ranked) if ok)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(relevant, K)))
    return {
        "p1": float(bool(ranked and ranked[0])),
        "p3": sum(ranked[:3]) / 3,
        "recall": sum(ranked) / min(relevant, K),
        "mrr": 1 / (first + 1) if first is not None else 0.0,
        "ndcg": gain / ideal if ideal else 0.0,
    }


def measure(svc: Any, config: RetrievalConfig, questions: list[dict[str, Any]]) -> dict[str, Any]:
    svc.retriever.search("warm up", Filters(), config)
    by_language: dict[str, list[dict[str, float]]] = {}
    latency, rejected, asked_off_topic, kept = [], 0, 0, 0
    for q in questions:
        result = svc.retriever.search(q["question"], Filters(), config)
        latency.append(result.timings_ms["total"])
        if q["scheme_id"] is None:
            asked_off_topic += 1
            rejected += not result.supported
            continue
        kept += result.supported
        ranked = [h.scheme_id == q["scheme_id"] and h.section in q["sections"] for h in result.hits]
        by_language.setdefault(q["language"], []).append(score(ranked, len(q["sections"])))
    every = [s for scores in by_language.values() for s in scores]
    return {
        **{k: mean([s[k] for s in every]) for k in every[0]},
        "by_language": {lang: mean([s["ndcg"] for s in scores]) for lang, scores in by_language.items()},
        "p50": percentile(latency, 0.5),
        "p95": percentile(latency, 0.95),
        "rejected": rejected,
        "off_topic": asked_off_topic,
        "kept": kept,
        "answerable": len(every),
    }


def run(model_dir: str = "") -> dict[str, Any]:
    questions = load("questions.json")
    rows, languages, rejection = [], [], []
    stacks = [("LSA", "lsa", "lexical", STEPS)]
    if model_dir and (Path(model_dir) / "bge-m3").exists():
        stacks.append(("bge-m3", "bge-m3", "bge-reranker-v2-m3", [STEPS[0], STEPS[3], STEPS[4]]))
    order = ["en", "hi", "bn", "ta", "te"]
    for label, embedder, reranker, steps in stacks:
        with service(embedder, reranker) as svc:
            for name, config in steps:
                m = measure(svc, config, questions)
                full = f"{label}: {name.replace(' (v1 search)', '' if label != 'LSA' else ' (v1 search)')}"
                rows.append([full, *[m[k] for k in ("p1", "p3", "recall", "mrr", "ndcg", "p50", "p95")]])
                languages.append([full, *[m["by_language"][x] for x in order]])
                if config.rerank:
                    rejection.append(
                        [full, f"{m['rejected']} of {m['off_topic']}", f"{m['kept']} of {m['answerable']}"]
                    )
    n = sum(q["scheme_id"] is not None for q in questions)
    return report(
        "Retrieval",
        f"{n} answerable questions in five languages, each labelled with the clauses that answer it, and "
        f"{len(questions) - n} questions the catalogue cannot answer (benchmarks/questions.json). "
        "The index holds the whole catalogue, including replaced schemes.",
        [
            table(
                "Finding the right clause",
                ["Pipeline", "P@1", "P@3", "Recall@5", "MRR", "NDCG@5", "Median ms", "95th pct. ms"],
                rows,
                "Recall counts at most five relevant clauses, since five passages are returned.",
                {"label": 0, "value": 5, "max": 1},
            ),
            table("NDCG@5 by language", ["Pipeline", "English", "Hindi", "Bengali", "Tamil", "Telugu"], languages),
            table(
                "Knowing when there is no answer",
                ["Pipeline", "Off-topic questions declined", "Answerable questions kept"],
                rejection,
                "Without a reranker there is no calibrated score, so nothing can be declined.",
            ),
        ],
        [
            "The questions and labels were written by the project's author from the catalogue text, not collected from citizens.",
            "The glossary used for query expansion was written before these questions but by the same author, so it may "
            "suit them better than it would suit real users.",
            "Hindi, Bengali, Tamil and Telugu have 8 answerable questions each. Differences of a few points between them mean little.",
        ],
    )
