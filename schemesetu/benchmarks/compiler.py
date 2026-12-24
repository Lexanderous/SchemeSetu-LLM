"""How well does Qwen2.5-7B-Instruct turn guideline text into rules? Scored from its recorded output."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from schemesetu.benchmarks.common import load, percentile, report, table
from schemesetu.corpus import load_all_guidelines, load_gold_rules
from schemesetu.evaluation.metrics import PRF, rule_extraction_prf, verdict_metrics
from schemesetu.evaluation.runner import _verdicts
from schemesetu.extraction.llm_extractor import LLMExtractor
from schemesetu.extraction.pattern import PatternExtractor
from schemesetu.extraction.pipeline import SchemeExtraction, extract_document, run_extraction
from schemesetu.llm import LLMResponse
from schemesetu.synth import generate_population, mask_profiles

RECORDED = "qwen_heldout_rules.jsonl"


class Replay:
    """Plays back what the model wrote, so scoring needs no model and always gives the same result."""

    name = "Qwen/Qwen2.5-7B-Instruct"

    def __init__(self, recorded: list[dict[str, Any]]) -> None:
        self.recorded = {r["scheme_id"]: r["raw"] for r in recorded}
        self.queue: list[str] = []

    def start(self, scheme_id: str) -> None:
        self.queue = list(self.recorded[scheme_id])

    def generate(self, messages: list[dict[str, str]], **_: Any) -> LLMResponse:
        # a request beyond what was recorded gets the last reply again; it cannot do better than the model did
        return LLMResponse(self.queue.pop(0) if len(self.queue) > 1 else self.queue[0])


def score(results: dict[str, SchemeExtraction], gold: dict[str, Any]) -> dict[str, Any]:
    sids = sorted(gold)
    rules = {s: results[s].scheme_rules() for s in sids}
    total, exact = PRF(), 0
    for s in sids:
        one = rule_extraction_prf(gold[s], rules[s])
        total = PRF(total.tp + one.tp, total.fp + one.fp, total.fn + one.fn)
        exact += one.f1 == 1.0
    profiles = mask_profiles(generate_population(300, seed=2026), seed=2026)
    reference = _verdicts(dict(gold), profiles, sids)
    approved = [s for s in sids if results[s].status == "auto_approved"]
    reviewed = {s: rules[s] if s in approved else gold[s] for s in sids}
    raw = verdict_metrics(reference, _verdicts(rules, profiles, sids))
    after = verdict_metrics(reference, _verdicts(reviewed, profiles, sids))
    return {
        "extraction": total.as_dict(),
        "usable": sum(r is not None for r in rules.values()),
        "exact": exact,
        "schemes": len(sids),
        "approved": len(approved),
        "approved_exact": sum(rule_extraction_prf(gold[s], rules[s]).f1 == 1.0 for s in approved),
        "raw": raw,
        "after": after,
    }


def run() -> dict[str, Any]:
    recorded = load(RECORDED)
    docs, gold = load_all_guidelines("heldout"), dict(load_gold_rules("heldout"))
    replay = Replay(recorded)
    extractor = LLMExtractor(replay, n_samples=1, max_repairs=1)
    qwen = {}
    for sid, doc in docs.items():
        replay.start(sid)
        qwen[sid] = extract_document(extractor, doc)
    failed_at_first = {r["scheme_id"] for r in recorded if r["rules"] is None}
    strict = {s: replace(e, rules=None, status="failed") if s in failed_at_first else e for s, e in qwen.items()}
    methods = [
        ("Pattern compiler", run_extraction(PatternExtractor(), "heldout")),
        ("Qwen2.5-7B-Instruct, as it ran", strict),
        ("Qwen2.5-7B-Instruct, brackets repaired", qwen),
    ]
    rows, triage = [], []
    for name, results in methods:
        m = score(results, gold)
        e = m["extraction"]
        n = m["schemes"]
        rows.append([name, f"{m['usable']} of {n}", f"{m['exact']} of {n}", e["precision"], e["recall"], e["f1"],
                     m["raw"]["accuracy"], m["raw"]["false_eligible_rate"]])  # fmt: skip
        triage.append([name, f"{m['approved']} of {n}", f"{m['approved_exact']} of {m['approved']}",
                       m["after"]["accuracy"], m["after"]["false_eligible_rate"]])  # fmt: skip
    seconds = [r["seconds"] for r in recorded]
    return report(
        "Rule compiler",
        f"{len(docs)} guideline documents that neither the pattern compiler nor the prompt was tuned on. Compiled rules are "
        "compared with hand-written ones, then both decide the same 300 synthetic people.",
        [
            table(
                "Compiled rules against hand-written rules",
                [
                    "Compiler",
                    "Usable rules",
                    "Exactly right",
                    "Precision",
                    "Recall",
                    "F1",
                    "Verdict accuracy",
                    "False positive rate",
                ],
                rows,
                "Precision, recall and F1 count single conditions. A scheme without usable rules answers 'more information "
                "needed' and loses recall on all its conditions.",
                {"label": 0, "value": 5, "max": 1},
            ),
            table(
                "With a person reviewing what the checks do not approve",
                [
                    "Compiler",
                    "Approved without review",
                    "Of those, exactly right",
                    "Verdict accuracy",
                    "False positive rate",
                ],
                triage,
                "This assumes the reviewer corrects every rule set they are given.",
            ),
        ],
        [
            f"Qwen ran as 4-bit weights on a CPU, one greedy sample per document and at most one repair round. The median "
            f"document took {percentile(seconds, 0.5)} seconds. Self-consistency over several samples was not measured.",
            f"In the run, {len(failed_at_first)} documents failed because the model left out closing brackets. The parser now "
            "repairs that. The repaired row was computed later from the same saved output, after seeing those failures, so "
            "treat it as an estimate and the row above it as the measured result.",
            "The documents are summaries written for this project, shorter and cleaner than real government PDFs.",
        ],
    )
