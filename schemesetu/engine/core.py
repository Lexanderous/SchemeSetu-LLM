"""Deterministic three-valued (Kleene) eligibility engine.

The engine never calls a model. Given a compiled rule set and a (possibly partial)
profile it returns one of three verdicts together with a proof trace in which every
leaf carries the guideline citation that justifies it. Missing profile fields
evaluate to UNKNOWN, which propagates through AND / OR / NOT with strong Kleene
semantics, so the engine can say "needs more information" and name exactly which
answers could still change the outcome.
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any

from pydantic import BaseModel

from schemesetu.dsl.model import AllNode, AnyNode, Condition, NotNode, Op, SchemeRules


class Tri(str, Enum):
    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"

    def __invert__(self) -> Tri:
        if self is Tri.TRUE:
            return Tri.FALSE
        if self is Tri.FALSE:
            return Tri.TRUE
        return Tri.UNKNOWN


class Verdict(str, Enum):
    ELIGIBLE = "eligible"
    NOT_ELIGIBLE = "not_eligible"
    NEEDS_MORE_INFO = "needs_more_info"

    @classmethod
    def from_tri(cls, t: Tri) -> Verdict:
        return {Tri.TRUE: cls.ELIGIBLE, Tri.FALSE: cls.NOT_ELIGIBLE, Tri.UNKNOWN: cls.NEEDS_MORE_INFO}[t]


class TraceNode(BaseModel):
    type: str
    status: Tri
    description: str | None = None
    field: str | None = None
    op: str | None = None
    expected: Any = None
    observed: Any = None
    section: str | None = None
    quote: str | None = None
    children: list[TraceNode] = []


class EligibilityResult(BaseModel):
    scheme_id: str
    verdict: Verdict
    rule_digest: str
    missing_fields: list[str]
    failed_conditions: list[str]
    trace: TraceNode


def _compare(op: Op, observed: Any, expected: Any) -> bool:
    if op is Op.EQ:
        return observed == expected
    if op is Op.NEQ:
        return observed != expected
    if op is Op.LT:
        return observed < expected
    if op is Op.LTE:
        return observed <= expected
    if op is Op.GT:
        return observed > expected
    if op is Op.GTE:
        return observed >= expected
    if op is Op.IN:
        return observed in expected
    if op is Op.NOT_IN:
        return observed not in expected
    raise ValueError(op)


def evaluate_node(node: Any, profile: dict[str, Any]) -> TraceNode:
    if isinstance(node, Condition):
        observed = profile.get(node.field)
        status = (
            Tri.UNKNOWN if observed is None else (Tri.TRUE if _compare(node.op, observed, node.value) else Tri.FALSE)
        )
        return TraceNode(
            type="condition",
            status=status,
            description=node.describe(),
            field=node.field,
            op=node.op.value,
            expected=node.value,
            observed=observed,
            section=node.citation.section,
            quote=node.citation.quote,
        )
    if isinstance(node, NotNode):
        child = evaluate_node(node.child, profile)
        return TraceNode(type="not", status=~child.status, children=[child])
    if isinstance(node, AllNode | AnyNode):
        children = [evaluate_node(c, profile) for c in node.children]
        statuses = {c.status for c in children}
        if isinstance(node, AllNode):
            status = Tri.FALSE if Tri.FALSE in statuses else (Tri.TRUE if statuses == {Tri.TRUE} else Tri.UNKNOWN)
        else:
            status = Tri.TRUE if Tri.TRUE in statuses else (Tri.FALSE if statuses == {Tri.FALSE} else Tri.UNKNOWN)
        return TraceNode(type=node.type, status=status, children=children)
    raise TypeError(f"unsupported node {type(node)!r}")


def _missing(trace: TraceNode, out: list[str]) -> None:
    if trace.status is not Tri.UNKNOWN:
        return
    if trace.type == "condition" and trace.field and trace.field not in out:
        out.append(trace.field)
    for child in trace.children:
        _missing(child, out)


def _failed(trace: TraceNode, out: list[str], negated: bool = False) -> None:
    """Collect human-readable reasons for a FALSE verdict (conditions that decided it)."""
    if trace.type == "condition":
        if (trace.status is Tri.FALSE and not negated) or (trace.status is Tri.TRUE and negated):
            prefix = "NOT " if negated else ""
            out.append(f"{prefix}{trace.description} (section {trace.section})")
        return
    if trace.type == "not":
        for child in trace.children:
            _failed(child, out, not negated)
        return
    for child in trace.children:
        _failed(child, out, negated)


def evaluate(rules: SchemeRules, profile: dict[str, Any]) -> EligibilityResult:
    trace = evaluate_node(rules.rule, profile)
    missing: list[str] = []
    _missing(trace, missing)
    failed: list[str] = []
    if trace.status is Tri.FALSE:
        _failed(trace, failed)
    return EligibilityResult(
        scheme_id=rules.scheme_id,
        verdict=Verdict.from_tri(trace.status),
        rule_digest=rules.digest(),
        missing_fields=missing,
        failed_conditions=failed,
        trace=trace,
    )


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def issue_certificate(rules: SchemeRules, profile: dict[str, Any], result: EligibilityResult) -> dict[str, Any]:
    """Produce a self-contained, re-checkable eligibility certificate.

    The certificate binds the verdict to the exact rule version (digest) and to the
    subset of profile facts the rule depends on. Anyone holding the same rule set can
    recompute the verdict with :func:`verify_certificate`.
    """
    facts = {k: profile[k] for k in sorted(rules.fields()) if k in profile}
    body = {
        "scheme_id": rules.scheme_id,
        "rule_digest": rules.digest(),
        "facts": facts,
        "verdict": result.verdict.value,
    }
    body["certificate_id"] = hashlib.sha256(_canonical(body).encode()).hexdigest()
    return body


def certificate_message(certificate: dict[str, Any]) -> str:
    """What a server signs: the id already commits to scheme, rule version, facts and verdict."""
    return f"certificate/{certificate.get('certificate_id')}"


def verify_certificate(rules: SchemeRules, certificate: dict[str, Any]) -> tuple[bool, str]:
    body = {k: certificate.get(k) for k in ("scheme_id", "rule_digest", "facts", "verdict")}
    if hashlib.sha256(_canonical(body).encode()).hexdigest() != certificate.get("certificate_id"):
        return False, "certificate_id does not match certificate body (tampered)"
    if body["scheme_id"] != rules.scheme_id:
        return False, "scheme mismatch"
    if body["rule_digest"] != rules.digest():
        return False, f"rule version changed: certificate {body['rule_digest']} vs current {rules.digest()}"
    recomputed = evaluate(rules, dict(body["facts"] or {})).verdict.value
    if recomputed != body["verdict"]:
        return False, f"verdict mismatch: certificate says {body['verdict']}, engine says {recomputed}"
    return True, "verified"
