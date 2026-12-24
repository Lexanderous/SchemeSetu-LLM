"""Public scheme catalogue."""

from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from schemesetu.analytics import Analytics
from schemesetu.api.deps import OptionalUser, get_service
from schemesetu.catalog import CATEGORIES, DOCUMENT_KINDS
from schemesetu.engine import evaluate
from schemesetu.knowledge.retrieval import Filters, RetrievalConfig
from schemesetu.ontology import STATES
from schemesetu.recommend import conditions, is_new

router = APIRouter(prefix="/api/v1/catalog", tags=["catalogue"])
CARD = (
    "scheme_id name summary level state status superseded_by status_note department categories last_verified_on "
    "needs_human_check portal"
).split()


def limits(rules: Any) -> dict[str, Any]:
    """Facts for filtering, read from the executable rule so that they cannot drift from it."""
    out: dict[str, Any] = {"min_age": None, "max_age": None, "max_income": None, "gender": None}
    for c in rules.conditions() if rules else []:
        if c.field == "age" and c.op.value == "gte":
            out["min_age"] = c.value
        elif c.field == "age" and c.op.value == "lte":
            out["max_age"] = c.value
        elif c.field == "annual_income" and c.op.value in ("lte", "lt"):
            out["max_income"] = c.value
        elif c.field == "monthly_income" and c.op.value == "lte":
            out["max_income"] = c.value * 12
        elif c.field == "gender" and c.op.value == "eq":
            out["gender"] = c.value
    return out


def card(service: Any, entry: dict[str, Any]) -> dict[str, Any]:
    rules = service.rules.get(entry["scheme_id"])
    return {
        **{k: entry[k] for k in CARD},
        "limits": limits(rules),
        "conditions": len(rules.conditions()) if rules else 0,
        "sources": len(entry["sources"]),
        "is_new": is_new(entry),
    }


@router.get("")
def list_schemes(request: Request, q: str | None = None):
    """All schemes, or those matching a search in any supported language, best first."""
    service = get_service(request)
    entries = service.entries
    order = list(entries)
    matched: dict[str, str] = {}
    if q and q.strip():
        result = service.retriever.search(q[:200], Filters(), RetrievalConfig(k=40, candidates=60, rerank_depth=30))
        # "passport" should not find every scheme that asks for passport-size photographs
        hits = [h for h in result.hits if h.heading != "Documents needed"]
        best = max((h.score for h in hits), default=0.0)
        if result.supported and best >= result.threshold:
            for h in hits:
                if h.scheme_id in entries and h.score >= 0.3 * best:
                    matched.setdefault(h.scheme_id, h.text)
        order = [*result.plan.scheme_ids, *(s for s in matched if s not in result.plan.scheme_ids)]
    return {
        "schemes": [{**card(service, entries[s]), "match": matched.get(s)} for s in order if s in entries],
        "total": len(entries),
    }


@router.get("/meta")
def meta(request: Request):
    service = get_service(request)
    counts = Counter(e["state"] for e in service.entries.values() if e["state"])
    return {
        "categories": list(CATEGORIES),
        "document_kinds": DOCUMENT_KINDS,
        "states": [{"id": s, "schemes": counts.get(s, 0)} for s in STATES],
        "stats": Analytics.catalogue(service.entries),
        "engine": {
            "embedder": service.kb.embedder.name,
            "reranker": service.settings.reranker,
            "llm": service.llm.name if service.llm else None,
            "ocr": service.documents.ocr.name if service.documents.ocr else None,
            "demo": service.settings.demo,
        },
    }


@router.get("/{scheme_id}")
def detail(request: Request, scheme_id: str, user: OptionalUser):
    service = get_service(request)
    entry = service.entries.get(scheme_id)
    if entry is None:
        raise HTTPException(404, "unknown scheme")
    rules = service.rules.get(scheme_id)
    doc = service.docs[scheme_id]
    evaluation = None
    if rules is not None:
        facts = service.accounts.profile(user.id)[0] if user else {}
        res = service.recommend(facts, user.id if user else None)
        evaluation = next(r for r in res["results"] if r["scheme_id"] == scheme_id)
        evaluation["trace"] = service.check(facts, [scheme_id], audit=False)[0].trace
    purpose = set(entry["categories"]) - {"financial"}
    related = sorted(
        (e for e in service.entries.values() if e["scheme_id"] != scheme_id and e["status"] == "active"),
        key=lambda e: (-len(purpose & set(e["categories"])), e["state"] != entry["state"], e["scheme_id"]),
    )
    return {
        **entry,
        "is_new": is_new(entry),
        "limits": limits(rules),
        "document_labels": {d: DOCUMENT_KINDS[d] for d in entry["documents"]},
        "clauses": [{"section": c.section, "heading": c.heading, "text": c.text} for c in doc.clauses],
        "rule": rules.model_dump(mode="json")["rule"] if rules else None,
        "rule_digest": rules.digest() if rules else None,
        "blank_conditions": conditions(evaluate(rules, {}).trace) if rules else [],
        "evaluation": evaluation,
        "related": [card(service, e) for e in related if purpose & set(e["categories"])][:4],
        "documents_in_kb": [s for s in service.kb.sources(scheme_id) if s["source_type"] != "guideline"],
    }
