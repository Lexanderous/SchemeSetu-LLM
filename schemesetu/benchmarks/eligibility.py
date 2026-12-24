"""Does the engine reach the verdict the guidelines call for, including when answers are missing?

The reference here is not the rule files: it is a second implementation, written as plain Python straight from the
clauses in data/catalog/guidelines. An error in a rule, in the engine or in the three-valued logic shows up as a
disagreement between the two.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from itertools import product
from typing import Any

from schemesetu.benchmarks.common import report, table
from schemesetu.corpus import load_gold_rules
from schemesetu.dsl import SchemeRules
from schemesetu.engine import evaluate
from schemesetu.ontology import ASKABLE_FIELDS, FIELD_MAP, STATES, FieldType, normalise_profile
from schemesetu.synth import generate_population

P = dict[str, Any]
WB = "west_bengal"


def _woman(p: P) -> bool:
    return p["gender"] == "female"


def _sc_st(p: P) -> bool:
    return p["social_category"] in ("sc", "st")


# One function per open scheme. Clause numbers refer to data/catalog/guidelines/<scheme>.md.
ORACLE: dict[str, Callable[[P], bool]] = {
    "annapurna_wb": lambda p: (
        _woman(p) and p["state"] == WB and 25 <= p["age"] <= 60  # 3.1 to 3.3
        and not p["is_income_taxpayer"] and not p["is_govt_employee"]  # 4.1, 4.2
    ),
    "atal_pension": lambda p: 18 <= p["age"] <= 40 and p["has_bank_account"] and not p["is_income_taxpayer"],
    "igndps": lambda p: p["disability_percent"] >= 40 and p["is_bpl"],
    "ignoaps": lambda p: p["age"] >= 60 and p["is_bpl"],
    "ignwps": lambda p: _woman(p) and p["marital_status"] == "widowed" and 40 <= p["age"] <= 79 and p["is_bpl"],
    "kanyashree": lambda p: (
        _woman(p) and p["state"] == WB and 13 <= p["age"] <= 18 and p["marital_status"] == "single"
        and p["school_class"] >= 8
        and (p["annual_income"] <= 120_000 or p["disability_percent"] >= 40)  # 3.6 and its waiver
    ),
    "krishak_bandhu": lambda p: (
        p["state"] == WB and (p["land_holding_hectares"] > 0 or p["is_recorded_sharecropper"])
    ),
    "pm_jay": lambda p: p["is_bpl"] or p["age"] >= 70,
    "pm_kisan": lambda p: (
        p["land_holding_hectares"] > 0 and not p["is_income_taxpayer"] and not p["is_govt_employee"]
    ),
    "pm_svanidhi": lambda p: p["occupation"] == "street_vendor",
    "pm_sym": lambda p: (
        p["occupation"] in ("unorganised_worker", "street_vendor") and 18 <= p["age"] <= 40  # 3.1, 3.2
        and p["annual_income"] // 12 <= 15_000 and not p["is_epfo_member"] and not p["is_income_taxpayer"]
    ),
    "pm_ujjwala": lambda p: (
        _woman(p) and p["age"] >= 18 and (p["is_bpl"] or _sc_st(p)) and not p["has_lpg_connection"]
    ),
    "pmay_g": lambda p: (
        p["residence"] == "rural"
        and not (p["has_pucca_house"] or p["is_income_taxpayer"] or p["is_govt_employee"])
        and p["land_holding_hectares"] < 2.02  # 4.4: 5 acres or more
    ),
    "pmay_u": lambda p: p["residence"] == "urban" and p["annual_income"] <= 900_000 and not p["has_pucca_house"],
    "pmjjby": lambda p: 18 <= p["age"] <= 50 and p["has_bank_account"],
    "pmmvy": lambda p: (
        _woman(p) and p["is_pregnant"] and p["age"] >= 18 and p["num_children"] <= 1
        and (p["annual_income"] < 800_000 or p["is_bpl"] or _sc_st(p) or p["disability_percent"] >= 40)  # 3.4
        and not p["is_govt_employee"]
    ),
    "pmsby": lambda p: 18 <= p["age"] <= 70 and p["has_bank_account"],
    "post_matric_sc": lambda p: (
        p["social_category"] == "sc" and p["education_level"] == "post_matric" and p["annual_income"] <= 250_000
    ),
    "rupashree": lambda p: (
        _woman(p) and p["age"] >= 18 and p["state"] == WB and p["marital_status"] == "single"
        and p["is_getting_married"] and p["annual_income"] <= 150_000
    ),
    "sabooj_sathi": lambda p: p["state"] == WB and p["school_class"] == 9 and p["attends_govt_school"],
    "standup_india": lambda p: p["age"] >= 18 and p["is_starting_new_enterprise"] and (_woman(p) or _sc_st(p)),
    "sukanya_samriddhi": lambda p: p["has_girl_child_under_10"],
    "vbgramg": lambda p: p["residence"] == "rural" and p["age"] >= 18,
}  # fmt: skip

# Verdicts only change at these values, so trying them all covers every possible answer to a hidden question.
EDGES: dict[str, list[Any]] = {
    "age": [5, 12, 13, 17, 18, 19, 24, 25, 39, 40, 41, 50, 51, 59, 60, 61, 69, 70, 71, 79, 80],
    "annual_income": [0, 120_000, 120_001, 150_000, 150_001, 180_000, 180_012, 250_000, 250_001,
                      799_999, 800_000, 900_000, 900_001],
    "land_holding_hectares": [0.0, 0.01, 2.01, 2.02, 2.03],
    "disability_percent": [0, 39, 40, 41],
    "num_children": [0, 1, 2],
    "school_class": [0, 7, 8, 9, 10],
    "state": [WB, "kerala"],
}  # fmt: skip


def options(field: str) -> list[Any]:
    if field in EDGES:
        return EDGES[field]
    spec = FIELD_MAP[field]
    return [True, False] if spec.type is FieldType.BOOL else list(spec.values)


def truth(sid: str, profile: P, hidden: list[str]) -> str:
    """The three-valued verdict by exhaustion: certain only if every possible answer leads to the same result."""
    full = {f: profile[f] for f in ASKABLE_FIELDS}
    seen = {
        bool(ORACLE[sid]({**full, **dict(zip(hidden, values, strict=True))}))
        for values in product(*(options(f) for f in hidden))
    }
    return "needs_more_info" if len(seen) == 2 else ("eligible" if seen.pop() else "not_eligible")


def two_valued(rules: SchemeRules, known: P) -> str:
    """What a form without 'I do not know' does: a missing answer counts as no."""
    return "eligible" if evaluate(rules, known).verdict.value == "eligible" else "not_eligible"


def cases(n: int, seed: int) -> list[tuple[P, list[str]]]:
    """Complete and partly hidden profiles, a third of them pushed onto a threshold."""
    rng = random.Random(seed)
    out = []
    for i, p in enumerate(generate_population(n, seed=seed, extended=True)):
        p = {f: p[f] for f in ASKABLE_FIELDS}
        if rng.random() < 0.7:
            p["state"] = rng.choice([WB, WB, *STATES])  # enough state residents to exercise the state schemes
        if i % 3 == 0:
            for field in rng.sample([f for f in EDGES if f != "state"], 2):
                p[field] = rng.choice(EDGES[field])
        out.append((p, rng.sample(list(ASKABLE_FIELDS), rng.choice([1, 2, 3])) if i % 2 else []))
    return out


def scores(gold: list[str], pred: list[str]) -> list[Any]:
    pairs = Counter(zip(gold, pred, strict=True))
    tp = pairs["eligible", "eligible"]
    said = sum(v for (_, p), v in pairs.items() if p == "eligible")
    actual = sum(v for (g, _), v in pairs.items() if g == "eligible")
    precision, recall = tp / said if said else 0.0, tp / actual if actual else 0.0
    wrong_no = pairs["eligible", "not_eligible"]
    return [
        sum(v for (g, p), v in pairs.items() if g == p) / len(gold),
        precision,
        recall,
        2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        (said - tp) / (len(gold) - actual),
        wrong_no / actual if actual else 0.0,
    ]


def run(n: int = 1500, seed: int = 2026) -> dict[str, Any]:
    rules = load_gold_rules("catalog")
    if set(rules) != set(ORACLE):
        raise RuntimeError(f"schemes without a reference implementation: {set(rules) ^ set(ORACLE)}")
    sets: dict[str, dict[str, list[str]]] = {
        k: {"gold": [], "engine": [], "two": []} for k in ("Every answer given", "Some answers missing")
    }
    disagreements: Counter[str] = Counter()
    unknown = premature = 0
    for profile, hidden in cases(n, seed):
        known = normalise_profile({k: v for k, v in profile.items() if k not in hidden})
        bucket = sets["Some answers missing" if hidden else "Every answer given"]
        for sid, r in rules.items():
            gold, engine = truth(sid, profile, hidden), evaluate(r, known).verdict.value
            bucket["gold"].append(gold)
            bucket["engine"].append(engine)
            bucket["two"].append(two_valued(r, known))
            disagreements[sid] += gold != engine
            unknown += engine == "needs_more_info"
            premature += gold == "needs_more_info" and engine != gold
    rows = []
    for name, b in sets.items():
        rows.append([f"Rule engine, {name.lower()}", len(b["gold"]), *scores(b["gold"], b["engine"])])
        rows.append([f"Missing counts as no, {name.lower()}", len(b["gold"]), *scores(b["gold"], b["two"])])
    total = sum(len(b["gold"]) for b in sets.values())
    return report(
        "Eligibility",
        f"{n} synthetic people checked against {len(rules)} open schemes, {total:,} decisions. A third have values placed "
        "exactly on or next to a limit. Half have one to three answers hidden. The reference verdict comes from a separate "
        "plain-Python implementation of the guideline clauses (schemesetu/benchmarks/eligibility.py).",
        [
            table(
                "Verdicts against the reference",
                [
                    "Method",
                    "Decisions",
                    "Accuracy",
                    "Precision",
                    "Recall",
                    "F1",
                    "False positive rate",
                    "False negative rate",
                ],
                rows,
                "Accuracy is over three outcomes: may qualify, does not qualify, more information needed. A false negative "
                "is a person told no who qualifies. Saying no where the answer is still open lowers accuracy only.",
            ),
            table(
                "Three-valued consistency",
                ["Check", "Result"],
                [
                    ["Decisions where the engine asked for more information", unknown],
                    ["Decisions given although a missing answer could still change them", premature],
                    [
                        "Schemes where engine and reference ever disagree",
                        ", ".join(s for s, v in disagreements.items() if v) or "none",
                    ],
                ],
            ),
        ],
        [
            "Rules and reference were written by the same author from the same clauses. Agreement shows the rules say what the "
            "clauses say. It does not show that the clauses are complete or up to date.",
            "The people are synthetic. Their answers are plausible combinations, not a sample of applicants.",
        ],
    )
