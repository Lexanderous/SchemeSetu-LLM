"""Explanations generated from the engine's proof trace."""

from __future__ import annotations

from schemesetu.engine import EligibilityResult, TraceNode, Tri, Verdict
from schemesetu.extraction import prompts
from schemesetu.llm import LLMBackend
from schemesetu.ontology import FIELD_MAP


def _fmt(value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and value >= 1000:
        return f"{value:,}"
    return str(value).replace("_", " ")


def _supporting_leaves(node: TraceNode, want: Tri, negated: bool = False) -> list[tuple[TraceNode, bool]]:
    """Leaves that justify `node` having status `want`."""
    if node.type == "condition":
        return [(node, negated)]
    if node.type == "not":
        return _supporting_leaves(node.children[0], ~want, not negated)
    decisive_all = (node.type == "all" and want is Tri.TRUE) or (node.type == "any" and want is Tri.FALSE)
    out: list[tuple[TraceNode, bool]] = []
    if decisive_all:
        for c in node.children:
            out.extend(_supporting_leaves(c, want, negated))
    else:
        # an AND that is FALSE: report every failing child; an OR that is TRUE: one satisfied branch suffices
        for c in node.children:
            if c.status is want:
                out.extend(_supporting_leaves(c, want, negated))
                if node.type == "any":
                    break
    return out


def _leaf_sentence(leaf: TraceNode, negated: bool, satisfied: bool) -> str:
    field = leaf.field or ""
    label = field.replace("_", " ")
    req = leaf.description or ""
    if negated:
        req = f"not ({req})"
    observed = _fmt(leaf.observed)
    if satisfied:
        return f"Requirement '{req}' is met: your {label} is {observed} [{leaf.section}]."
    return f"Requirement '{req}' is not met: your {label} is {observed} [{leaf.section}]."


def proof_outline(result: EligibilityResult) -> list[str]:
    tr = result.trace
    if result.verdict is Verdict.ELIGIBLE:
        return [_leaf_sentence(leaf, neg, True) for leaf, neg in _supporting_leaves(tr, Tri.TRUE)]
    if result.verdict is Verdict.NOT_ELIGIBLE:
        leaves = _supporting_leaves(tr, Tri.FALSE)
        # report only the leaves that actually failed (for an AND, one failing child suffices)
        return [_leaf_sentence(leaf, neg, False) for leaf, neg in leaves if (leaf.status is Tri.FALSE) != neg]
    return []


def explain(result: EligibilityResult, scheme_title: str) -> str:
    if result.verdict is Verdict.ELIGIBLE:
        head = f"You appear to be eligible for {scheme_title}."
    elif result.verdict is Verdict.NOT_ELIGIBLE:
        head = f"You do not appear to be eligible for {scheme_title}."
    else:
        qs = [FIELD_MAP[FIELD_MAP[f].derived_from or f].question for f in result.missing_fields]
        need = " ".join(dict.fromkeys(qs))
        return f"More information is needed to decide {scheme_title}. Please answer: {need}"
    return " ".join([head, *proof_outline(result)])


def explain_with_llm(backend: LLMBackend, result: EligibilityResult, scheme_title: str) -> str:
    """LLM paraphrase of the template explanation; checked afterwards by the faithfulness checker."""
    template = explain(result, scheme_title)
    messages = [
        {"role": "system", "content": prompts.EXPLAIN_SYSTEM},
        {"role": "user", "content": f"Verdict: {result.verdict.value}\nProof:\n{template}"},
    ]
    return backend.generate(messages, temperature=0.3, max_tokens=300).text.strip()
