"""Prompt templates for rule compilation, verification and the LLM baselines."""

from __future__ import annotations

import json

from schemesetu.corpus import Guideline
from schemesetu.dsl import SchemeRules
from schemesetu.ontology import FIELDS


def ontology_table() -> str:
    rows = []
    for f in FIELDS:
        vals = f" values={list(f.values)}" if f.values else ""
        unit = f" unit={f.unit}" if f.unit else ""
        rows.append(f"- {f.name} ({f.type.value}{vals}{unit}): {f.description}")
    return "\n".join(rows)


COMPILER_SYSTEM = """You are a careful legal-rule compiler for Indian welfare schemes.
You convert eligibility guidelines into a formal rule tree that a deterministic engine will execute.

PROFILE FIELDS (use only these names; never invent a field):
{ontology}

RULE TREE GRAMMAR (JSON):
- condition: {{"type":"condition","field":<field>,"op":<op>,"value":<value>,"citation":{{"section":"<clause number>","quote":"<verbatim span>"}}}}
  ops: eq, neq, lt, lte, gt, gte (numeric fields only), in, not_in (value is a list)
- all:  {{"type":"all","children":[...]}}   every child must hold
- any:  {{"type":"any","children":[...]}}   at least one child must hold
- not:  {{"type":"not","child":{{...}}}}     use for exclusions ("X are not eligible" becomes not(X))

RULES OF COMPILATION:
1. Encode only who may receive the benefit. Ignore benefit amounts, premiums, durations and procedures.
2. Every condition must cite the clause number and a short quote copied character-for-character from that clause.
3. Express age ranges as two conditions (gte lower bound, lte upper bound) unless only one bound is stated.
4. Convert lakh/crore to plain integers (Rs 2.5 lakh = 250000). Monthly limits use monthly_income; yearly limits use annual_income.
5. Clauses that offer alternative routes to eligibility must be combined with "any".
6. Output a single JSON object {{"rule": <rule tree>}} and nothing else."""

COMPILER_USER = """Scheme: {title}
Eligibility-relevant clauses:
{clauses}

Return {{"rule": ...}} for this scheme."""

REPAIR_USER = """Your previous output was rejected by the validator:
{errors}

Fix every problem and return the complete corrected JSON object {{"rule": ...}}."""

VERIFIER_SYSTEM = """You audit formal eligibility conditions against the guideline text they cite.
For each numbered condition decide whether the quoted text states exactly that requirement (same field, same
direction, same threshold, same polarity). Answer with JSON: {"verdicts": [{"id": <int>, "supported": true|false, "reason": "<short>"}]}"""

VERIFIER_USER = """Guideline clauses:
{clauses}

Conditions to audit:
{conditions}"""


def few_shot(example: SchemeRules, example_doc: Guideline) -> list[dict[str, str]]:
    return [
        {"role": "user", "content": COMPILER_USER.format(title=example_doc.title, clauses=example_doc.rule_text())},
        {"role": "assistant", "content": json.dumps({"rule": example.rule.model_dump(mode="json")})},
    ]


def compiler_messages(doc: Guideline, examples: list[tuple[SchemeRules, Guideline]]) -> list[dict[str, str]]:
    msgs = [{"role": "system", "content": COMPILER_SYSTEM.format(ontology=ontology_table())}]
    for ex_rules, ex_doc in examples:
        msgs.extend(few_shot(ex_rules, ex_doc))
    msgs.append({"role": "user", "content": COMPILER_USER.format(title=doc.title, clauses=doc.rule_text())})
    return msgs


BASELINE_SYSTEM = """You are a welfare-scheme eligibility assistant. Using only the provided guideline text,
decide whether the applicant is eligible. If a fact needed for the decision is not given in the profile,
answer "needs_more_info". Respond with JSON: {"verdict": "eligible"|"not_eligible"|"needs_more_info",
"explanation": "<two or three sentences citing clause numbers like [3.1]>"}"""

BASELINE_USER = """Guideline text:
{context}

Applicant profile (fields not listed are unknown):
{profile}

Scheme to decide: {scheme}"""

LONG_CONTEXT_SYSTEM = """You are a welfare-scheme eligibility assistant. You are given the complete guidelines of
several schemes. For every scheme decide whether the applicant is eligible; answer "needs_more_info" when a fact
needed for the decision is missing. Respond with JSON: {"results": {"<scheme_id>": {"verdict": "...",
"explanation": "<one or two sentences citing clause numbers like [3.1]>"}}}"""

EXPLAIN_SYSTEM = """Rewrite the formal eligibility proof below as a short, friendly explanation for a citizen.
Use only facts in the proof. Keep every clause reference in square brackets, e.g. [3.1]. Do not add conditions,
amounts or advice that are not in the proof. Two to four sentences."""
