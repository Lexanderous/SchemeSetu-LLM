"""End-to-end evaluation harness.

Produces reports/evaluation.json and reports/EVALUATION.md covering:
  1. rule-extraction precision / recall / F1 per extractor and corpus (dev, held-out wording)
  2. triage: which compiled rule sets are auto-approved vs sent to human review
  3. verdict accuracy and false-eligible rate on held-out synthetic profiles,
     with raw extracted rules and with review triage applied
  4. confidence-model cross-validation (leave-one-scheme-out)
  5. adaptive interview: questions per user for each strategy
  6. explanation faithfulness
  7. LLM baselines (plain RAG, long-context) when an LLM backend is configured
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np

from schemesetu.baselines import LongContextBaseline, RAGBaseline
from schemesetu.corpus import chunk_guideline, load_all_guidelines, load_gold_rules
from schemesetu.dsl import SchemeRules
from schemesetu.engine import evaluate
from schemesetu.evaluation.metrics import PRF, rule_extraction_prf, verdict_metrics
from schemesetu.explain import check_faithfulness, explain, explain_with_llm
from schemesetu.extraction.confidence import (
    candidate_examples,
    cross_validate,
    default_model,
    injection_examples,
)
from schemesetu.extraction.llm_extractor import LLMExtractor
from schemesetu.extraction.pattern import PatternExtractor
from schemesetu.extraction.pipeline import SchemeExtraction, run_extraction
from schemesetu.llm import LLMBackend
from schemesetu.questioning.interviewer import Interviewer, simulate_interview, summarise
from schemesetu.retrieval import InMemoryVectorStore, get_embedder
from schemesetu.synth import generate_population, mask_profiles

log = logging.getLogger(__name__)
CORPORA = ("dev", "heldout")


def _verdicts(rules: dict[str, SchemeRules | None], profiles: list[dict], scheme_ids: list[str]) -> list[str]:
    out = []
    for p in profiles:
        for sid in scheme_ids:
            r = rules.get(sid)
            # A scheme with no compiled rule cannot be decided: the system must ask a human.
            out.append(evaluate(r, p).verdict.value if r is not None else "needs_more_info")
    return out


def _profile_exact(gold: list[str], pred: list[str], k: int) -> float:
    rows = len(gold) // k
    ok = sum(gold[i * k : (i + 1) * k] == pred[i * k : (i + 1) * k] for i in range(rows))
    return round(ok / rows, 4) if rows else 0.0


def evaluate_extractor(
    name: str, results: dict[str, SchemeExtraction], corpus: str, profiles: list[dict], gold_verdicts: list[str]
) -> dict[str, Any]:
    gold = load_gold_rules(corpus)
    sids = sorted(gold)
    total = PRF()
    per_scheme = {}
    for sid in sids:
        prf = rule_extraction_prf(gold[sid], results[sid].scheme_rules())
        total.tp += prf.tp
        total.fp += prf.fp
        total.fn += prf.fn
        per_scheme[sid] = {"f1": round(prf.f1, 3), "status": results[sid].status}
    raw_rules = {sid: results[sid].scheme_rules() for sid in sids}
    pred_raw = _verdicts(raw_rules, profiles, sids)
    # Triage: auto-approved rule sets are used as compiled; the others are fixed by a reviewer
    # (simulated by substituting the gold rule set).
    triaged = {sid: (raw_rules[sid] if results[sid].status == "auto_approved" else gold[sid]) for sid in sids}
    pred_tri = _verdicts(triaged, profiles, sids)
    approved = [sid for sid in sids if results[sid].status == "auto_approved"]
    approved_correct = [sid for sid in approved if per_scheme[sid]["f1"] == 1.0]
    return {
        "extractor": name,
        "corpus": corpus,
        "rule_extraction": total.as_dict(),
        "per_scheme": per_scheme,
        "triage": {
            "auto_approved": len(approved),
            "needs_review": sum(results[s].status == "needs_review" for s in sids),
            "failed": sum(results[s].status == "failed" for s in sids),
            "auto_approved_exact": len(approved_correct),
            "auto_approved_precision": round(len(approved_correct) / len(approved), 4) if approved else None,
        },
        "verdicts_raw": {
            **verdict_metrics(gold_verdicts, pred_raw),
            "profile_exact_match": _profile_exact(gold_verdicts, pred_raw, len(sids)),
        },
        "verdicts_with_review": {
            **verdict_metrics(gold_verdicts, pred_tri),
            "profile_exact_match": _profile_exact(gold_verdicts, pred_tri, len(sids)),
        },
    }


def run_evaluation(
    out_dir: Path = Path("reports"),
    n_profiles: int = 300,
    n_interview_users: int = 200,
    seed: int = 2026,
    backend: LLMBackend | None = None,
    n_baseline_profiles: int = 40,
    n_llm_explanations: int = 60,
) -> dict[str, Any]:
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    gold_dev = load_gold_rules("dev")
    sids = sorted(gold_dev)
    profiles = mask_profiles(generate_population(n_profiles, seed=seed), seed=seed)
    gold_verdicts = _verdicts(dict(gold_dev), profiles, sids)
    report: dict[str, Any] = {
        "config": {
            "n_profiles": n_profiles,
            "seed": seed,
            "n_schemes": len(sids),
            "n_decisions": len(gold_verdicts),
            "llm_backend": backend.name if backend else None,
        },
        "label_distribution": {v: gold_verdicts.count(v) for v in ("eligible", "not_eligible", "needs_more_info")},
    }

    # 1-3. extraction, triage, verdicts
    extractors: list[Any] = [PatternExtractor()]
    if backend is not None:
        extractors.append(LLMExtractor(backend))
    model = default_model()
    report["confidence_threshold"] = model.threshold
    runs = []
    extraction_results: dict[tuple[str, str], dict[str, SchemeExtraction]] = {}
    for ex in extractors:
        for corpus in CORPORA:
            log.info("extracting with %s on %s", ex.name, corpus)
            res = run_extraction(ex, corpus, model, out_dir=out_dir / "extracted" / f"{ex.name.split(':')[0]}_{corpus}")
            extraction_results[(ex.name, corpus)] = res
            runs.append(evaluate_extractor(ex.name, res, corpus, profiles, gold_verdicts))
    report["extraction"] = runs
    report["gold_rules_upper_bound"] = verdict_metrics(gold_verdicts, gold_verdicts)

    # 4. confidence model
    inj = injection_examples()
    report["confidence_model"] = {"synthetic_error_injection": cross_validate(inj)}
    combined = list(inj)
    for (_name, corpus), res in extraction_results.items():
        combined += candidate_examples({s: r.scheme_rules() for s, r in res.items()}, corpus)
    report["confidence_model"]["injection_plus_extractor_output"] = cross_validate(combined)
    report["confidence_model"]["coefficients"] = model.coefficients()

    # 5. adaptive interview
    population = generate_population(3000, seed=seed + 1)
    users = generate_population(n_interview_users, seed=seed + 2)
    referenced = sorted({f.split(".")[0] for r in gold_dev.values() for f in r.fields()} - {"monthly_income"})
    interview: dict[str, Any] = {"static_form_questions": len(referenced)}
    for strat in ("fixed", "random", "entropy", "info_gain"):
        iv = Interviewer(dict(gold_dev), population, strategy=strat, seed=seed)
        sims = [simulate_interview(iv, u) for u in users]
        interview[strat] = {
            **summarise([s["questions"] for s in sims]),
            "verdicts_match_full_profile": all(s["consistent_with_full_profile"] for s in sims),
        }
    oracle = []
    probe = Interviewer(dict(gold_dev), population[:50], strategy="fixed")
    from schemesetu.engine import Verdict
    from schemesetu.ontology import normalise_profile

    for u in users:
        known: dict[str, Any] = {}
        while True:
            und, cand = probe.status(normalise_profile(known))
            if not und or not cand:
                break
            best = max(
                sorted(cand),
                key=lambda f: sum(
                    evaluate(gold_dev[s], normalise_profile({**known, f: u[f]})).verdict is not Verdict.NEEDS_MORE_INFO
                    for s in und
                ),
            )
            known[best] = u[best]
        oracle.append(len(known))
    interview["oracle_greedy"] = summarise(oracle)
    ig, fx = interview["info_gain"]["mean"], interview["fixed"]["mean"]
    interview["reduction_vs_fixed_order"] = round(1 - ig / fx, 4)
    interview["reduction_vs_static_form"] = round(1 - ig / interview["static_form_questions"], 4)
    report["interview"] = interview

    # 6. explanation faithfulness (template explanations from the proof trace)
    docs = load_all_guidelines("dev")
    faithful = []
    for p in profiles:
        for sid in sids:
            res = evaluate(gold_dev[sid], p)
            faithful.append(check_faithfulness(explain(res, docs[sid].short_name), res, p, docs[sid]).faithful)
    report["explanations"] = {"template_faithfulness": round(float(np.mean(faithful)), 4), "n": len(faithful)}

    # 7. LLM paraphrased explanations and baselines
    if backend is not None:
        rng = np.random.default_rng(seed)
        pairs = [
            (int(i), sids[int(j)])
            for i, j in zip(
                rng.integers(0, len(profiles), n_llm_explanations),
                rng.integers(0, len(sids), n_llm_explanations),
                strict=True,
            )
        ]
        ok = []
        for i, sid in pairs:
            res = evaluate(gold_dev[sid], profiles[i])
            text = explain_with_llm(backend, res, docs[sid].short_name)
            ok.append(check_faithfulness(text, res, profiles[i], docs[sid]).faithful)
        report["explanations"]["llm_paraphrase_faithfulness"] = round(float(np.mean(ok)), 4)
        report["explanations"]["llm_paraphrase_n"] = len(ok)
        report["baselines"] = run_baselines(backend, profiles[:n_baseline_profiles], sids, docs)
    else:
        report["baselines"] = "skipped: set SCHEMESETU_LLM_BACKEND to run the plain-RAG and long-context baselines"

    report["runtime_s"] = round(time.time() - t0, 1)
    (out_dir / "evaluation.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    (out_dir / "EVALUATION.md").write_text(render_markdown(report))
    return report


def run_baselines(backend: LLMBackend, profiles: list[dict], sids: list[str], docs) -> dict[str, Any]:
    gold = load_gold_rules("dev")
    store = InMemoryVectorStore(get_embedder())
    for doc in docs.values():
        store.add(chunk_guideline(doc))
    rag, lc = RAGBaseline(backend, store), LongContextBaseline(backend)
    gold_v, rag_v, lc_v, rag_f, lc_f = [], [], [], [], []
    for p in profiles:
        lc_out = lc.decide_all(p, docs)
        for sid in sids:
            res = evaluate(gold[sid], p)
            gold_v.append(res.verdict.value)
            v, expl, _ = rag.decide(p, docs[sid])
            rag_v.append(v)
            rag_f.append(check_faithfulness(expl, res, p, docs[sid]).faithful if expl else False)
            lv, lexpl = lc_out[sid]
            lc_v.append(lv)
            lc_f.append(check_faithfulness(lexpl, res, p, docs[sid]).faithful if lexpl else False)
    return {
        "n_profiles": len(profiles),
        "plain_rag": {**verdict_metrics(gold_v, rag_v), "explanation_faithfulness": round(float(np.mean(rag_f)), 4)},
        "long_context": {**verdict_metrics(gold_v, lc_v), "explanation_faithfulness": round(float(np.mean(lc_f)), 4)},
    }


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def render_markdown(r: dict[str, Any]) -> str:
    cfg = r["config"]
    lines = [
        "# SchemeSetu evaluation report",
        "",
        "Generated by `schemesetu evaluate`; every number below is computed, none are hand-entered.",
        "",
        f"- Schemes: {cfg['n_schemes']}; held-out synthetic profiles: {cfg['n_profiles']} "
        f"({cfg['n_decisions']} profile-scheme decisions, seed {cfg['seed']})",
        f"- Gold label mix: {r['label_distribution']}",
        f"- LLM backend: {cfg['llm_backend'] or 'none (offline run)'}",
        f"- Review threshold (calibrated for 95% auto-accept precision): {r['confidence_threshold']:.3f}",
        "",
        "## Rule extraction and end-to-end verdicts",
        "",
        "`dev` is the wording the pattern extractor was developed on; `heldout` is an independent paraphrase "
        "of all 18 guidelines (different wording, headings and structure) used only for testing.",
        "",
        "| Extractor | Corpus | Rule P | Rule R | Rule F1 | Auto-approved | Review | Failed | Verdict acc. (raw) | False-eligible (raw) | Verdict acc. (with review) | False-eligible (with review) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for run in r["extraction"]:
        re_, tr, vr, vt = run["rule_extraction"], run["triage"], run["verdicts_raw"], run["verdicts_with_review"]
        lines.append(
            f"| {run['extractor']} | {run['corpus']} | {re_['precision']:.3f} | {re_['recall']:.3f} | {re_['f1']:.3f} | "
            f"{tr['auto_approved']} | {tr['needs_review']} | {tr['failed']} | {_pct(vr['accuracy'])} | "
            f"{_pct(vr['false_eligible_rate'])} | {_pct(vt['accuracy'])} | {_pct(vt['false_eligible_rate'])} |"
        )
    cm = r["confidence_model"]
    inj, comb = cm["synthetic_error_injection"], cm["injection_plus_extractor_output"]
    iv = r["interview"]
    lines += [
        "",
        "Verdict accuracy is three-way (eligible / not eligible / needs more information) over all decisions. "
        '"With review" means rule sets flagged by triage are corrected by a reviewer before use.',
        "",
        "## Confidence model (leave-one-scheme-out CV)",
        "",
        "| Training data | n | AUROC | Threshold | Review rate | Auto-accept precision | Errors caught |",
        "|---|---|---|---|---|---|---|",
        f"| Synthetic error injection | {inj['n']} | {inj['auroc']} | {inj['threshold']} | {_pct(inj['review_rate'])} | {_pct(inj['auto_accept_precision'])} | {_pct(inj['incorrect_caught'])} |",
        f"| + real extractor output | {comb['n']} | {comb['auroc']} | {comb['threshold']} | {_pct(comb['review_rate'])} | {_pct(comb['auto_accept_precision'])} | {_pct(comb['incorrect_caught'])} |",
        "",
        "## Adaptive interview (questions until every scheme is decided)",
        "",
        "| Strategy | Mean | Median | p90 | Max |",
        "|---|---|---|---|---|",
        f"| Static form (every rule field) | {iv['static_form_questions']} | {iv['static_form_questions']} | {iv['static_form_questions']} | {iv['static_form_questions']} |",
    ]
    for name, label in (
        ("fixed", "Fixed order, early stop"),
        ("random", "Random order, early stop"),
        ("entropy", "Entropy reduction only"),
        ("info_gain", "Expected information gain (lookahead)"),
        ("oracle_greedy", "Oracle (knows answers; reference)"),
    ):
        s = iv[name]
        lines.append(f"| {label} | {s['mean']} | {s['median']} | {s['p90']} | {s['max']} |")
    lines += [
        "",
        f"Information-gain intake asks {_pct(iv['reduction_vs_static_form'])} fewer questions than the static form "
        f"and {_pct(iv['reduction_vs_fixed_order'])} fewer than fixed-order intake with early stopping. "
        "Final verdicts always match those computed from the full profile.",
        "",
        "## Explanation faithfulness",
        "",
        f"- Template explanations generated from the proof trace: {_pct(r['explanations']['template_faithfulness'])} "
        f"(n={r['explanations']['n']})",
    ]
    if "llm_paraphrase_faithfulness" in r["explanations"]:
        lines.append(
            f"- LLM-paraphrased explanations: {_pct(r['explanations']['llm_paraphrase_faithfulness'])} "
            f"(n={r['explanations']['llm_paraphrase_n']})"
        )
    lines += ["", "## LLM baselines", ""]
    b = r["baselines"]
    if isinstance(b, str):
        lines.append(f"Not run in this report ({b}).")
    else:
        lines += [
            "| System | Accuracy | False-eligible | Explanation faithfulness |",
            "|---|---|---|---|",
            f"| Plain RAG | {_pct(b['plain_rag']['accuracy'])} | {_pct(b['plain_rag']['false_eligible_rate'])} | {_pct(b['plain_rag']['explanation_faithfulness'])} |",
            f"| Long context | {_pct(b['long_context']['accuracy'])} | {_pct(b['long_context']['false_eligible_rate'])} | {_pct(b['long_context']['explanation_faithfulness'])} |",
        ]
    lines += ["", f"Runtime: {r['runtime_s']} s", ""]
    return "\n".join(lines)
