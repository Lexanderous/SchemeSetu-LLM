"""Evaluation metrics."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass

from schemesetu.dsl.model import Op, SchemeRules, signed_conditions
from schemesetu.ontology import FIELD_MAP, FieldType

_NEGATE = {
    Op.EQ: Op.NEQ,
    Op.NEQ: Op.EQ,
    Op.LT: Op.GTE,
    Op.GTE: Op.LT,
    Op.GT: Op.LTE,
    Op.LTE: Op.GT,
    Op.IN: Op.NOT_IN,
    Op.NOT_IN: Op.IN,
}


def canonical_literals(rules: SchemeRules | None) -> set[tuple[str, str, str]]:
    """Polarity-normalised literals: NOT(x == True) becomes x == False, NOT(age >= 18) becomes age < 18."""
    if rules is None:
        return set()
    out: set[tuple[str, str, str]] = set()
    for cond, negated in signed_conditions(rules.rule):
        op, value = cond.op, cond.value
        if negated:
            if FIELD_MAP[cond.field].type is FieldType.BOOL and op in (Op.EQ, Op.NEQ):
                value = not value
            else:
                op = _NEGATE[op]
        if FIELD_MAP[cond.field].type is FieldType.BOOL and op is Op.NEQ:
            op, value = Op.EQ, not value
        out.add((cond.field, op.value, json.dumps(value, sort_keys=True)))
    return out


@dataclass
class PRF:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict[str, float]:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
        }


def rule_extraction_prf(gold: SchemeRules, pred: SchemeRules | None) -> PRF:
    g, p = canonical_literals(gold), canonical_literals(pred)
    return PRF(tp=len(g & p), fp=len(p - g), fn=len(g - p))


def verdict_metrics(gold_verdicts: list[str], pred_verdicts: list[str]) -> dict[str, float]:
    """Three-way accuracy, false-eligible rate and confusion counts."""
    n = len(gold_verdicts)
    correct = sum(g == p for g, p in zip(gold_verdicts, pred_verdicts, strict=True))
    not_eligible_gold = [i for i, g in enumerate(gold_verdicts) if g != "eligible"]
    false_eligible = sum(pred_verdicts[i] == "eligible" for i in not_eligible_gold)
    eligible_gold = [i for i, g in enumerate(gold_verdicts) if g == "eligible"]
    false_ineligible = sum(pred_verdicts[i] == "not_eligible" for i in eligible_gold)
    confusion = Counter(f"{g}->{p}" for g, p in zip(gold_verdicts, pred_verdicts, strict=True))
    return {
        "n": n,
        "accuracy": round(correct / n, 4) if n else 0.0,
        "false_eligible_rate": round(false_eligible / len(not_eligible_gold), 4) if not_eligible_gold else 0.0,
        "false_ineligible_rate": round(false_ineligible / len(eligible_gold), 4) if eligible_gold else 0.0,
        "confusion": dict(sorted(confusion.items())),
    }
