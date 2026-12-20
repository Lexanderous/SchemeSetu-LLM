"""Symbolic verifier: grounds every extracted condition in the guideline text.

For each candidate condition the verifier computes interpretable features. They are
used (a) as hard checks that can reject a rule outright and (b) as inputs to the
learned confidence model that decides which rules go to human review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from schemesetu.corpus import Guideline, section_role
from schemesetu.dsl.model import Condition, Op
from schemesetu.extraction.numbers import is_grounded
from schemesetu.ontology import FIELD_MAP, FieldType

FEATURE_NAMES = (
    "quote_in_section",
    "quote_in_document",
    "section_is_rule_section",
    "section_is_benefit",
    "polarity_consistent",
    "numeric_grounded",
    "field_cue_in_quote",
    "value_cue_in_quote",
    "op_cue_consistent",
    "canonical_polarity_consistent",
    "quote_length_ok",
    "sample_agreement",
    "llm_verifier",
)

VALUE_CUES: dict[tuple[str, Any], tuple[str, ...]] = {
    ("gender", "female"): ("woman", "women", "widow", "mother", "female", "girl"),
    ("gender", "male"): ("man", "men", "male"),
    ("residence", "rural"): ("rural", "village", "gram"),
    ("residence", "urban"): ("urban", "city", "town"),
    ("social_category", "sc"): ("scheduled caste", "sc"),
    ("social_category", "st"): ("scheduled tribe", "st"),
    ("social_category", "obc"): ("other backward", "obc"),
    ("occupation", "farmer"): ("farmer", "cultivat"),
    ("occupation", "unorganised_worker"): ("unorganised", "unorganized"),
    ("occupation", "street_vendor"): ("street vendor", "hawker", "vending"),
    ("occupation", "student"): ("student",),
    ("marital_status", "widowed"): ("widow",),
    ("education_level", "post_matric"): ("post-matric", "post matric", "class xi"),
    ("num_children", 0): ("no living child", "first child", "first living child"),
}

_NEGATIVE_CUES = (
    "not eligible",
    "excluded",
    "exclusion",
    "no existing",
    "shall not",
    "is not",
    "cannot",
    "not covered",
)


_RANGE = re.compile(r"(\d[\d,\.]*)\s*(?:years)?\s*(?:and|to|up to|-)\s*(\d[\d,\.]*)")
_NEG_WORDS = (" no ", " not ", "cannot", "excluded", "ineligible", "do not", "outside")


def _op_consistent(op: Op, value: Any, quote: str) -> float:
    """Direction check: in a stated range 'A to B', gte must use A and lte must use B."""
    if op not in (Op.GTE, Op.GT, Op.LTE, Op.LT):
        if op in (Op.NEQ, Op.NOT_IN):
            return float(any(w in f" {quote} " for w in _NEG_WORDS) or "other than" in quote)
        return 1.0
    m = _RANGE.search(quote)
    if m and isinstance(value, int | float):
        try:
            lo, hi = float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))
        except ValueError:
            lo = hi = None
        if lo is not None and hi is not None and lo < hi:
            if op in (Op.GTE, Op.GT):
                return float(abs(value - lo) < 1e-9)
            return float(abs(value - hi) < 1e-9)
    cues = {
        Op.GTE: ("or above", "and above", "at least", "or older", "or more", "minimum", "completed", "from", "adult"),
        Op.GT: ("above", "more than", "exceed", "own", "holding", "over"),
        Op.LTE: ("not exceed", "or less", "or below", "up to", "upto", "maximum", "no more than", "at most"),
        Op.LT: ("below", "less than", "under", "younger", "not yet"),
    }[op]
    return float(any(c in f" {quote} " for c in cues))


def _canonical_negative(cond: Condition, negated: bool) -> bool | None:
    spec = FIELD_MAP[cond.field]
    if spec.type is FieldType.BOOL:
        value = bool(cond.value)
        if cond.op is Op.NEQ:
            value = not value
        return (not value) != negated
    if spec.type is FieldType.ENUM:
        return (cond.op in (Op.NEQ, Op.NOT_IN)) != negated
    return None


def has_cue(cue: str, text: str) -> bool:
    """Cue match anchored at a word start (so 'rs' does not match inside 'years')."""
    return re.search(r"(?<![a-z0-9])" + re.escape(cue), text) is not None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


@dataclass
class ConditionCheck:
    features: dict[str, float]
    hard_failures: list[str]


def check_condition(
    cond: Condition,
    negated: bool,
    doc: Guideline,
    *,
    sample_agreement: float = 0.5,
    llm_verifier: float = 0.5,
) -> ConditionCheck:
    spec = FIELD_MAP[cond.field]
    quote = _norm(cond.citation.quote)
    section_text = _norm(doc.section_text(cond.citation.section))
    doc_text = _norm(" ".join(c.text for c in doc.clauses))
    clause = next((c for c in doc.clauses if c.section == cond.citation.section), None)
    role = section_role(clause.heading) if clause else "other"
    hard: list[str] = []

    f: dict[str, float] = {}
    f["quote_in_section"] = float(bool(quote) and quote in section_text)
    f["quote_in_document"] = float(bool(quote) and quote in doc_text)
    if not f["quote_in_document"]:
        hard.append("citation quote does not occur in the guideline")
    f["section_is_rule_section"] = float(role in ("eligibility", "exclusion"))
    f["section_is_benefit"] = float(role == "benefit")
    is_exclusion = role == "exclusion" or any(c in quote for c in _NEGATIVE_CUES)
    f["polarity_consistent"] = float(is_exclusion == negated)

    if spec.type in (FieldType.INT, FieldType.FLOAT) and isinstance(cond.value, int | float):
        grounded = is_grounded(float(cond.value), quote)
        if cond.value == 0 and cond.op in (Op.GT, Op.EQ):
            grounded = grounded or any(w in quote for w in ("own", "no living", "first"))
        if cond.field == "monthly_income" and "month" not in quote:
            grounded = False
        f["numeric_grounded"] = float(grounded)
    else:
        f["numeric_grounded"] = 1.0

    f["field_cue_in_quote"] = float(
        any(has_cue(cue, quote) for cue in spec.cues) or cond.field.replace("_", " ") in quote
    )
    if spec.type is FieldType.BOOL:
        f["value_cue_in_quote"] = f["field_cue_in_quote"]
    elif isinstance(cond.value, list):
        hits = [any(has_cue(c, quote) for c in VALUE_CUES.get((cond.field, v), (str(v),))) for v in cond.value]
        f["value_cue_in_quote"] = sum(hits) / len(hits)
    elif spec.type is FieldType.ENUM or (cond.field, cond.value) in VALUE_CUES:
        cues = VALUE_CUES.get((cond.field, cond.value), (str(cond.value).replace("_", " "),))
        f["value_cue_in_quote"] = float(any(has_cue(c, quote) for c in cues))
    else:
        f["value_cue_in_quote"] = f["numeric_grounded"]

    f["op_cue_consistent"] = _op_consistent(cond.op, cond.value, quote)
    canon_neg = _canonical_negative(cond, negated)
    if canon_neg is None:
        f["canonical_polarity_consistent"] = 1.0
    else:
        stated_negative = role == "exclusion" or any(w in f" {quote} " for w in _NEG_WORDS)
        f["canonical_polarity_consistent"] = float(canon_neg == stated_negative)
    f["quote_length_ok"] = float(3 <= len(quote.split()) <= 40)
    f["sample_agreement"] = sample_agreement
    f["llm_verifier"] = llm_verifier
    return ConditionCheck(features=f, hard_failures=hard)


def feature_vector(features: dict[str, float]) -> list[float]:
    return [features[name] for name in FEATURE_NAMES]
