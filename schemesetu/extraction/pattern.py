"""Pattern extractor: a purely symbolic rule compiler (no LLM).

It reads only the Eligibility and Exclusions sections, applies a lexicon and a set of
regular expressions per clause, and assembles a rule tree. It serves two purposes:
an offline fallback that keeps the whole system runnable without a GPU, and a
non-neural baseline for the rule-extraction evaluation. It is deliberately general
(no per-scheme special cases), so it makes the kind of mistakes one would expect.
"""

from __future__ import annotations

import re
from typing import Any

from schemesetu.corpus import Clause, Guideline
from schemesetu.dsl import SchemeRules
from schemesetu.extraction.numbers import parse_amount

# phrase -> (field, op, value)
BOOL_LEXICON: list[tuple[str, tuple[str, str, Any]]] = [
    (r"below (the )?poverty line|\bbpl\b", ("is_bpl", "eq", True)),
    (r"income[- ]tax", ("is_income_taxpayer", "eq", True)),
    (
        r"government employees?|government service|employment with the central or state government",
        ("is_govt_employee", "eq", True),
    ),
    (r"\bepfo\b|\besic\b|\bnps\b", ("is_epfo_member", "eq", True)),
    (r"savings bank account|post office (savings )?account", ("has_bank_account", "eq", True)),
    (r"pucca house", ("has_pucca_house", "eq", True)),
    (r"lpg connection", ("has_lpg_connection", "eq", True)),
    (r"\bpregnant\b", ("is_pregnant", "eq", True)),
    (r"greenfield|new enterprise", ("is_starting_new_enterprise", "eq", True)),
    (r"girl child below 10", ("has_girl_child_under_10", "eq", True)),
]

ENUM_LEXICON: list[tuple[str, tuple[str, str, Any]]] = [
    (r"\bwoman\b|\bwomen\b|\bwidow\b|\bmother\b", ("gender", "eq", "female")),
    (r"\bwidow\b", ("marital_status", "eq", "widowed")),
    (r"rural area", ("residence", "eq", "rural")),
    (r"urban area", ("residence", "eq", "urban")),
    (r"\bfarmer\b", ("occupation", "eq", "farmer")),
    (r"unorganised worker", ("occupation", "eq", "unorganised_worker")),
    (r"street vendor|hawker", ("occupation", "eq", "street_vendor")),
    (r"post-matric|post matric", ("education_level", "eq", "post_matric")),
    (r"no living children|first child", ("num_children", "eq", 0)),
    (r"own cultivable land|owns? (agricultural )?land", ("land_holding_hectares", "gt", 0)),
]

_AGE_RANGE = re.compile(r"(?:between|aged|age group of)\s+(\d{1,3})\s+(?:and|to)\s+(\d{1,3})\s+years", re.I)
_AGE_MIN = re.compile(r"(\d{1,3})\s+years(?: of age)?\s+(?:or|and)\s+(?:above|older|more)", re.I)
_AGE_MIN2 = re.compile(r"aged\s+(\d{1,3})\s+years\s+and\s+above", re.I)
_AGE_MAX = re.compile(r"below\s+(\d{1,3})\s+years", re.I)
_PERCENT_MIN = re.compile(r"(\d{1,3})\s+percent\s+or\s+more", re.I)
_INCOME = re.compile(r"(rs\.?\s*[\d,\.]+\s*(?:lakh|crore)?)", re.I)


def _cond(field: str, op: str, value: Any, clause: Clause, quote: str) -> dict[str, Any]:
    return {
        "type": "condition",
        "field": field,
        "op": op,
        "value": value,
        "citation": {"section": clause.section, "quote": quote.strip().rstrip(".")},
    }


def _span(text: str, match: re.Match[str], pad: int = 40) -> str:
    start = max(0, match.start() - pad)
    end = min(len(text), match.end() + pad)
    # snap to word boundaries so the quote stays verbatim and readable
    while start > 0 and text[start - 1] not in " ,;(":
        start -= 1
    while end < len(text) and text[end] not in " ,;.)":
        end += 1
    return text[start:end]


def literals_from_clause(clause: Clause) -> list[dict[str, Any]]:
    text = clause.text
    low = text.lower()
    lits: list[dict[str, Any]] = []
    age_done = False

    if m := _AGE_RANGE.search(text):
        lo, hi = int(m.group(1)), int(m.group(2))
        quote = _span(text, m, 10)
        lits += [_cond("age", "gte", lo, clause, quote), _cond("age", "lte", hi, clause, quote)]
        age_done = True
    if not age_done and (m := _AGE_MIN.search(text) or _AGE_MIN2.search(text)):
        if "percent" not in low:
            lits.append(_cond("age", "gte", int(m.group(1)), clause, _span(text, m, 10)))
            age_done = True
    if not age_done and (m := _AGE_MAX.search(text)):
        lits.append(_cond("age", "lt", int(m.group(1)), clause, _span(text, m, 10)))
    if m := _PERCENT_MIN.search(text):
        if "disab" in low:
            lits.append(_cond("disability_percent", "gte", int(m.group(1)), clause, _span(text, m, 30)))

    if "income" in low and (m := _INCOME.search(text)):
        amount = parse_amount(m.group(1))
        if amount is not None:
            field = "monthly_income" if "month" in low else "annual_income"
            op = "lt" if re.search(r"less than|below", low) and "or less" not in low else "lte"
            lits.append(_cond(field, op, int(amount), clause, _span(text, m, 40)))

    for pattern, (field, op, value) in BOOL_LEXICON + ENUM_LEXICON:
        if m := re.search(pattern, low):
            if any(lit["field"] == field for lit in lits):
                continue
            lits.append(_cond(field, op, value, clause, _span(text, m, 30)))

    has_sc = "scheduled caste" in low
    has_st = "scheduled tribe" in low
    if has_sc or has_st:
        m = re.search(r"scheduled (caste|tribe)", text, re.I)
        assert m is not None
        quote = _span(text, m, 40)
        if has_sc and has_st:
            lits.append(_cond("social_category", "in", ["sc", "st"], clause, quote))
        else:
            lits.append(_cond("social_category", "eq", "sc" if has_sc else "st", clause, quote))
    return lits


def _combine(lits: list[dict[str, Any]], disjunctive: bool) -> dict[str, Any] | None:
    if not lits:
        return None
    if len(lits) == 1:
        return lits[0]
    return {"type": "any" if disjunctive else "all", "children": lits}


def _clause_is_disjunctive(clause: Clause, lits: list[dict[str, Any]]) -> bool:
    fields = {lit["field"] for lit in lits}
    return len(fields) > 1 and bool(re.search(r",\s*or\b|\bor the applicant\b|\bor must\b", clause.text, re.I))


class PatternExtractor:
    name = "pattern"

    def extract(self, doc: Guideline) -> SchemeRules | None:
        eligibility = doc.clauses_by_role("eligibility")
        exclusions = doc.clauses_by_role("exclusion")

        pos_parts: list[dict[str, Any]] = []
        alt_pathways = 0
        for clause in eligibility:
            lits = literals_from_clause(clause)
            node = _combine(lits, _clause_is_disjunctive(clause, lits))
            if node is None:
                continue
            pos_parts.append(node)
            if re.search(r"\bare eligible\b|irrespective of", clause.text, re.I):
                alt_pathways += 1

        # Several clauses that each independently confer eligibility are alternatives.
        disjoint_clauses = alt_pathways >= 2 and alt_pathways == len(pos_parts)
        flat: list[dict[str, Any]] = []
        for part in pos_parts:
            if part["type"] == "all" and not disjoint_clauses:
                flat.extend(part["children"])
            else:
                flat.append(part)
        positive = _combine(flat, disjoint_clauses)

        negatives: list[dict[str, Any]] = []
        for clause in exclusions:
            lits = literals_from_clause(clause)
            node = _combine(lits, False)
            if node is not None:
                negatives.append({"type": "not", "child": node})

        parts = ([positive] if positive else []) + negatives
        if not parts:
            return None
        if positive and positive["type"] == "all":
            parts = positive["children"] + negatives
        root = parts[0] if len(parts) == 1 else {"type": "all", "children": parts}
        return SchemeRules(scheme_id=doc.scheme_id, rule=root, extracted_by=self.name)
