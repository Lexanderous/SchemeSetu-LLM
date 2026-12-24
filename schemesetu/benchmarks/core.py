"""The version 1 evaluation (rule compiler, confidence model, interviewer) as tables. The corpus is frozen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from schemesetu.benchmarks.common import report, table


def tables(e: dict[str, Any]) -> list[dict[str, Any]]:
    extraction = [
        [f"{x['extractor'].title()} compiler, {'tuned' if x['corpus'] == 'dev' else 'unseen'} documents",
         *[x["rule_extraction"][k] for k in ("precision", "recall", "f1")],
         x["verdicts_raw"]["accuracy"], x["verdicts_raw"]["false_eligible_rate"]]
        for x in e["extraction"]
    ]  # fmt: skip
    names = {
        "fixed": "Fixed order", "random": "Random order", "entropy": "Highest entropy", "info_gain": "Information gain (used)",
        "oracle_greedy": "Greedy with perfect knowledge",
    }  # fmt: skip
    interview = [
        [label, e["interview"][k]["mean"], e["interview"][k]["median"], e["interview"][k]["p90"]]
        for k, label in names.items()
    ]
    confidence = e["confidence_model"]["synthetic_error_injection"]
    return [
        table(
            "Rule compiler without a language model",
            ["Documents", "Precision", "Recall", "F1", "Verdict accuracy", "False positive rate"],
            extraction,
            "Verdicts come from the compiled rules with no human review.",
        ),
        table(
            "Questions needed before every scheme is decided",
            ["Order of questions", "Mean", "Median", "90th percentile"],
            interview,
            f"The complete form has {e['interview']['static_form_questions']} questions.",
        ),
        table(
            "Confidence model on injected errors",
            ["Injected errors", "AUROC", "Errors sent to a reviewer", "All conditions sent to a reviewer"],
            [[confidence["positives"], confidence["auroc"], confidence["incorrect_caught"], confidence["review_rate"]]],
        ),
        table(
            "Explanations",
            ["Explanations checked", "Agree with the proof"],
            [[e["explanations"]["n"], e["explanations"]["template_faithfulness"]]],
        ),
    ]


def run() -> dict[str, Any]:
    from schemesetu.evaluation.runner import run_evaluation

    evaluation = run_evaluation(Path("reports"))
    return report(
        "Core engine",
        f"{evaluation['config']['n_schemes']} frozen guideline documents and {evaluation['config']['n_profiles']} synthetic "
        "people. This is the version 1 evaluation, kept unchanged so results stay comparable. "
        "Full detail in reports/EVALUATION.md.",
        tables(json.loads(json.dumps(evaluation))),
        [
            "The documents are summaries written for this project, not live scheme data.",
            "Errors for the confidence model are injected artificially, and real errors can look different.",
        ],
    )
