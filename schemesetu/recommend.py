"""Multi-scheme recommendation.

Eligibility comes from the rule engine and nothing else. Ranking only decides the order in which decided schemes are
shown, with a small weighted formula whose parts are returned with every result, so the order can be explained and
challenged. There is no learned or LLM-generated score.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from schemesetu.catalog import DOCUMENT_KINDS
from schemesetu.dsl import SchemeRules
from schemesetu.engine import TraceNode, Tri, Verdict, evaluate, issue_certificate
from schemesetu.explain import explain
from schemesetu.ontology import FIELD_MAP, normalise_profile

WEIGHTS = {"targeting": 0.35, "relevance": 0.30, "local": 0.15, "readiness": 0.10, "verified": 0.10}
RECENT_DAYS = 240
FIRST_IMPORT = "2026-12-24"
GROUPS = {"eligible": "eligible", "needs_more_info": "needs_info", "not_eligible": "not_eligible"}


def is_new(entry: dict[str, Any], today: date | None = None) -> bool:
    """Launched recently, or added to the catalogue after its first import."""
    today = today or date.today()
    launched = entry.get("launched_on")
    if launched and (today - date.fromisoformat(launched)).days <= RECENT_DAYS:
        return True
    added = entry["added_on"]
    return added > FIRST_IMPORT and (today - date.fromisoformat(added)).days <= RECENT_DAYS


def conditions(trace: TraceNode, negated: bool = False, optional: bool = False) -> list[dict[str, Any]]:
    """Flatten a proof trace. `outcome` is from the applicant's side; `needed` is False for an unused alternative."""
    if trace.type == "condition":
        status = ~trace.status if negated else trace.status
        return [
            {
                "field": trace.field,
                "op": trace.op,
                "expected": trace.expected,
                "observed": trace.observed,
                "negated": negated,
                "outcome": {Tri.TRUE: "passed", Tri.FALSE: "failed", Tri.UNKNOWN: "unknown"}[status],
                "needed": not optional,
                "section": trace.section,
                "quote": trace.quote,
            }
        ]
    if trace.type == "not":
        return conditions(trace.children[0], not negated, optional)
    settled = trace.type == "any" and trace.status is Tri.TRUE
    out = []
    for child in trace.children:
        out.extend(conditions(child, negated, optional or (settled and child.status is not Tri.TRUE)))
    return out


def interests(profile: dict[str, Any]) -> dict[str, str]:
    """Scheme categories a profile points to, each with the fact that points there."""
    out: dict[str, str] = {}
    if profile.get("occupation") == "farmer" or (profile.get("land_holding_hectares") or 0) > 0:
        out["agriculture"] = "occupation"
    if profile.get("occupation") == "student" or (profile.get("school_class") or 0) > 0:
        out["education"] = "occupation"
    if profile.get("occupation") == "street_vendor":
        out["livelihood"] = "occupation"
    if profile.get("occupation") in ("unorganised_worker", "unemployed"):
        out["employment"] = "occupation"
    if profile.get("gender") == "female":
        out["women"] = "gender"
    if profile.get("is_pregnant"):
        out["health"] = "is_pregnant"
    if (profile.get("disability_percent") or 0) >= 40:
        out["disability"] = "disability_percent"
    if profile.get("marital_status") == "widowed":
        out["pension"] = "marital_status"
    if (profile.get("age") or 0) >= 55:
        out["pension"] = "age"
    if profile.get("has_pucca_house") is False:
        out["housing"] = "has_pucca_house"
    if profile.get("is_starting_new_enterprise"):
        out["enterprise"] = "is_starting_new_enterprise"
    return out


def _later_age(items: list[dict[str, Any]]) -> int | None:
    """If age is the only thing in the way and time will fix it, the age at which the scheme opens."""
    blocking = [c for c in items if c["outcome"] == "failed" and c["needed"]]
    if len(blocking) == 1 and blocking[0]["field"] == "age" and not blocking[0]["negated"]:
        if blocking[0]["op"] in ("gte", "gt"):
            return int(blocking[0]["expected"]) + (blocking[0]["op"] == "gt")
    return None


class Recommender:
    def __init__(
        self, entries: dict[str, dict[str, Any]], rules: dict[str, SchemeRules], population: list[dict[str, Any]]
    ) -> None:
        self.entries = entries
        self.rules = rules
        sample = population[:400]
        # Share of a broad synthetic population a scheme does *not* cover: accident insurance for every adult says
        # little about you, a pension for widows says a lot.
        self.targeting = {
            sid: 1 - sum(evaluate(r, p).verdict is Verdict.ELIGIBLE for p in sample) / max(1, len(sample))
            for sid, r in rules.items()
        }

    def recommend(
        self, raw_profile: dict[str, Any], confirmed_documents: set[str] | None = None, today: date | None = None
    ) -> dict[str, Any]:
        profile = normalise_profile(raw_profile)
        have, today = confirmed_documents or set(), today or date.today()
        likes = interests(profile)
        results = []
        for sid, entry in self.entries.items():
            rules = self.rules.get(sid)
            if entry["status"] != "active" or rules is None:
                continue
            res = evaluate(rules, profile)
            items = conditions(res.trace)
            needed = [c for c in items if c["needed"]]
            decided = [c for c in needed if c["outcome"] != "unknown"]
            matched = [c for c in entry["categories"] if c in likes]
            docs = [{"kind": d, "label": DOCUMENT_KINDS[d], "have": d in have} for d in entry["documents"]]
            factors = {
                "targeting": round(self.targeting.get(sid, 0.0), 3),
                "relevance": round(min(1.0, len(matched) / 2), 3),
                "local": 1.0 if entry["state"] and entry["state"] == profile.get("state") else 0.0,
                "readiness": round(sum(d["have"] for d in docs) / len(docs), 3) if docs else 0.0,
                "verified": 0.5 if entry["needs_human_check"] else 1.0,
            }
            results.append(
                {
                    "scheme_id": sid,
                    "name": entry["name"],
                    "summary": entry["summary"],
                    "level": entry["level"],
                    "state": entry["state"],
                    "department": entry["department"],
                    "categories": entry["categories"],
                    "group": GROUPS[res.verdict.value],
                    "verdict": res.verdict.value,
                    "score": round(sum(WEIGHTS[k] * v for k, v in factors.items()), 4),
                    "factors": factors,
                    "matched_categories": [{"category": c, "because": likes[c]} for c in matched],
                    "conditions": items,
                    "progress": round(len(decided) / len(needed), 3) if needed else 1.0,
                    "missing_fields": list(dict.fromkeys(FIELD_MAP[f].derived_from or f for f in res.missing_fields)),
                    "later_age": _later_age(items) if res.verdict is Verdict.NOT_ELIGIBLE else None,
                    "explanation": explain(res, entry["name"].split(":")[0]),
                    "documents": docs,
                    "cautions": entry["cautions"],
                    "is_new": is_new(entry, today),
                    "needs_human_check": entry["needs_human_check"],
                    "last_verified_on": entry["last_verified_on"],
                    "source": entry["sources"][0],
                    "rule_digest": res.rule_digest,
                    "certificate": issue_certificate(rules, profile, res),
                }
            )
        results.sort(
            key=lambda r: (
                ("eligible", "needs_info", "not_eligible").index(r["group"]),
                len(r["missing_fields"]) if r["group"] == "needs_info" else 0,
                -r["score"],
                r["scheme_id"],
            )
        )
        by_id = {r["scheme_id"]: r for r in results}
        for r in results:
            r["alternatives"] = self._alternatives(r, by_id) if r["group"] == "not_eligible" else []
        counts = {g: sum(r["group"] == g for r in results) for g in GROUPS.values()}
        return {"results": results, "counts": counts, "weights": WEIGHTS, "facts_used": sorted(profile)}

    @staticmethod
    def _alternatives(result: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """Open schemes with the same purpose. 'financial' describes how help is paid, not what it is for."""
        purpose = set(result["categories"]) - {"financial"}
        found = []
        for other in by_id.values():
            shared = purpose & (set(other["categories"]) - {"financial"})
            if other["group"] != "not_eligible" and shared:
                found.append((other["group"] != "eligible", -len(shared), -other["score"], other, sorted(shared)))
        found.sort(key=lambda x: x[:3])
        return [
            {"scheme_id": o["scheme_id"], "name": o["name"], "group": o["group"], "shared": shared}
            for _, _, _, o, shared in found[:3]
        ]
