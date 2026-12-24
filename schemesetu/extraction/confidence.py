"""Confidence model for human-review triage of extracted conditions.

A logistic-regression model maps verifier features to P(condition is correct). It is
trained on two sources:

* synthetic error injection: gold conditions (positives) and systematically corrupted
  copies of them (negatives): shifted thresholds, flipped operators, swapped fields,
  flipped polarity, citations pointing at benefit clauses, fabricated quotes;
* real extractor output labelled against gold, when available.

Evaluation uses leave-one-scheme-out cross-validation so no scheme's own conditions are
seen during training of the model that scores them.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import LeaveOneGroupOut

from schemesetu.corpus import Guideline, load_all_guidelines, load_gold_rules, section_role
from schemesetu.dsl import SchemeRules
from schemesetu.dsl.model import Condition, Op, signed_conditions
from schemesetu.evaluation.metrics import canonical_literals
from schemesetu.extraction.numbers import numbers_in
from schemesetu.extraction.verifier import FEATURE_NAMES, check_condition, feature_vector
from schemesetu.ontology import FIELD_MAP, V1_FIELDS, FieldType


@dataclass
class Example:
    scheme_id: str
    features: dict[str, float]
    label: int
    kind: str


def _literal(cond: Condition, negated: bool) -> tuple[str, str, str]:
    rule = {"type": "not", "child": cond} if negated else cond
    return next(iter(canonical_literals(SchemeRules(scheme_id="x", rule=rule))))


def _copy(cond: Condition, **updates: Any) -> Condition | None:
    data = cond.model_dump(mode="json")
    for k, v in updates.items():
        if k in ("section", "quote"):
            data["citation"][k] = v
        else:
            data[k] = v
    try:
        return Condition.model_validate(data)
    except ValueError:
        return None


_FLIP = {
    Op.GTE: Op.LTE,
    Op.LTE: Op.GTE,
    Op.GT: Op.LT,
    Op.LT: Op.GT,
    Op.EQ: Op.NEQ,
    Op.NEQ: Op.EQ,
    Op.IN: Op.NOT_IN,
    Op.NOT_IN: Op.IN,
}


def perturb(cond: Condition, negated: bool, doc: Guideline, rng: random.Random) -> list[tuple[str, Condition, bool]]:
    """Corrupted variants of a correct condition."""
    out: list[tuple[str, Condition, bool]] = []
    spec = FIELD_MAP[cond.field]
    if spec.type in (FieldType.INT, FieldType.FLOAT) and isinstance(cond.value, int | float):
        delta = rng.choice([1, 2, 5, 10]) * rng.choice([-1, 1])
        if c := _copy(cond, value=max(0, cond.value + delta) if cond.value + delta != cond.value else cond.value + 1):
            out.append(("threshold_shift", c, negated))
        benefit_nums = [n for cl in doc.clauses if section_role(cl.heading) == "benefit" for n in numbers_in(cl.text)]
        if benefit_nums and (c := _copy(cond, value=int(rng.choice(benefit_nums)))) and c.value != cond.value:
            out.append(("distractor_number", c, negated))
    if cond.op in _FLIP and (c := _copy(cond, op=_FLIP[cond.op].value)):
        out.append(("operator_flip", c, negated))
    out.append(("polarity_flip", cond, not negated))
    same_type = [f for f in V1_FIELDS if f.type is spec.type and f.name != cond.field and not f.is_derived]
    if same_type:
        other = rng.choice(same_type)
        value = cond.value
        if other.type is FieldType.ENUM:
            value = rng.choice(other.values) if not isinstance(cond.value, list) else [rng.choice(other.values)]
        if c := _copy(cond, field=other.name, value=value):
            out.append(("field_swap", c, negated))
    if spec.type is FieldType.ENUM and not isinstance(cond.value, list):
        alts = [v for v in spec.values if v != cond.value]
        if alts and (c := _copy(cond, value=rng.choice(alts))):
            out.append(("value_swap", c, negated))
    if spec.type is FieldType.BOOL and (c := _copy(cond, value=not cond.value)):
        out.append(("value_swap", c, negated))
    benefit = [
        cl
        for cl in doc.clauses
        if section_role(cl.heading) != "eligibility" and section_role(cl.heading) != "exclusion"
    ]
    if benefit:
        cl = rng.choice(benefit)
        words = cl.text.split()
        quote = " ".join(words[: min(len(words), 8)])
        if c := _copy(cond, section=cl.section, quote=quote):
            out.append(("wrong_section", c, negated))
    words = cond.citation.quote.split()
    if len(words) > 3:
        shuffled = words[:]
        rng.shuffle(shuffled)
        fabricated = " ".join(shuffled) + " as per norms"
        if c := _copy(cond, quote=fabricated):
            out.append(("fabricated_quote", c, negated))
    return out


def injection_examples(corpora: tuple[str, ...] = ("dev", "heldout"), seed: int = 13) -> list[Example]:
    rng = random.Random(seed)
    examples: list[Example] = []
    for corpus in corpora:
        gold = load_gold_rules(corpus)
        docs = load_all_guidelines(corpus)
        for sid, rules in gold.items():
            doc = docs[sid]
            gold_lits = canonical_literals(rules)
            for cond, negated in signed_conditions(rules.rule):
                feats = check_condition(cond, negated, doc).features
                examples.append(Example(sid, feats, 1, "gold"))
                for kind, bad, neg in perturb(cond, negated, doc, rng):
                    label = int(_literal(bad, neg) in gold_lits and kind not in ("wrong_section", "fabricated_quote"))
                    feats = check_condition(bad, neg, doc).features
                    examples.append(Example(sid, feats, label, kind))
    return examples


def candidate_examples(
    predicted: dict[str, SchemeRules | None], corpus: str, signals: dict[str, list[dict[str, float]]] | None = None
) -> list[Example]:
    """Label real extractor output against gold."""
    gold = load_gold_rules(corpus)
    docs = load_all_guidelines(corpus)
    out: list[Example] = []
    for sid, rules in predicted.items():
        if rules is None:
            continue
        gold_lits = canonical_literals(gold[sid])
        sig = (signals or {}).get(sid, [])
        for i, (cond, negated) in enumerate(signed_conditions(rules.rule)):
            extra = sig[i] if i < len(sig) else {}
            feats = check_condition(cond, negated, docs[sid], **extra).features
            out.append(Example(sid, feats, int(_literal(cond, negated) in gold_lits), "extracted"))
    return out


class ConfidenceModel:
    def __init__(self, threshold: float = 0.7) -> None:
        self.model = LogisticRegression(class_weight="balanced", max_iter=2000)
        self.threshold = threshold
        self.fitted = False

    def fit(self, examples: list[Example]) -> ConfidenceModel:
        X = np.array([feature_vector(e.features) for e in examples])
        y = np.array([e.label for e in examples])
        self.model.fit(X, y)
        self.fitted = True
        return self

    def predict(self, features: dict[str, float]) -> float:
        return float(self.model.predict_proba(np.array([feature_vector(features)]))[0, 1])

    def coefficients(self) -> dict[str, float]:
        return {n: round(float(c), 3) for n, c in zip(FEATURE_NAMES, self.model.coef_[0], strict=True)}


def precision_threshold(scores: np.ndarray, y: np.ndarray, target: float = 0.95) -> float:
    """Lowest threshold whose auto-accepted set reaches the target precision."""
    for t in np.unique(np.round(scores, 3)):
        acc = scores >= t
        if acc.any() and y[acc].mean() >= target:
            return float(t)
    return 1.0


def cross_validate(examples: list[Example], threshold: float | None = None) -> dict[str, Any]:
    """Leave-one-scheme-out CV: AUROC, review rate and precision of auto-accepted conditions."""
    X = np.array([feature_vector(e.features) for e in examples])
    y = np.array([e.label for e in examples])
    groups = np.array([e.scheme_id for e in examples])
    scores = np.zeros(len(examples))
    for train, test in LeaveOneGroupOut().split(X, y, groups):
        m = LogisticRegression(class_weight="balanced", max_iter=2000).fit(X[train], y[train])
        scores[test] = m.predict_proba(X[test])[:, 1]
    if threshold is None:
        threshold = precision_threshold(scores, y)
    accepted = scores >= threshold
    by_kind: dict[str, dict[str, float]] = {}
    for kind in sorted({e.kind for e in examples}):
        idx = [i for i, e in enumerate(examples) if e.kind == kind]
        by_kind[kind] = {"n": len(idx), "flagged_for_review": round(float(np.mean(~accepted[idx])), 3)}
    return {
        "n": int(len(y)),
        "positives": int(y.sum()),
        "auroc": round(float(roc_auc_score(y, scores)), 4) if len(set(y)) > 1 else None,
        "threshold": round(float(threshold), 3),
        "review_rate": round(float(np.mean(~accepted)), 4),
        "auto_accept_precision": round(float(y[accepted].mean()), 4) if accepted.any() else None,
        "incorrect_caught": round(float(np.mean(~accepted[y == 0])), 4) if (y == 0).any() else None,
        "by_kind": by_kind,
    }


_DEFAULT: ConfidenceModel | None = None


def calibrated_threshold(examples: list[Example], target: float = 0.95) -> float:
    """Threshold reaching the target auto-accept precision under leave-one-scheme-out CV."""
    X = np.array([feature_vector(e.features) for e in examples])
    y = np.array([e.label for e in examples])
    groups = np.array([e.scheme_id for e in examples])
    scores = np.zeros(len(examples))
    for train, test in LeaveOneGroupOut().split(X, y, groups):
        m = LogisticRegression(class_weight="balanced", max_iter=2000).fit(X[train], y[train])
        scores[test] = m.predict_proba(X[test])[:, 1]
    return precision_threshold(scores, y, target)


def default_model() -> ConfidenceModel:
    global _DEFAULT
    if _DEFAULT is None:
        examples = injection_examples()
        _DEFAULT = ConfidenceModel(threshold=calibrated_threshold(examples)).fit(examples)
    return _DEFAULT
