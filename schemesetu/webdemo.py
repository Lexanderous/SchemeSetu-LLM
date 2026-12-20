"""In-browser backend for the static demo.

The static build (scripts/build_static_demo.py) runs this module inside Pyodide, so the web UI works
with no server: the same rule engine, interviewer, explanations, certificates, semantic search and rule
compiler run in the visitor's browser. It implements the subset of the REST API the UI uses, with
in-memory state instead of a database. The LLM compiler is not available here (no model server).
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from typing import Any
from urllib.parse import parse_qs, urlsplit

from schemesetu.api.schemas import Question, SchemeVerdict
from schemesetu.corpus import load_all_guidelines, load_gold_rules, load_guideline, section_role
from schemesetu.engine import evaluate, issue_certificate, verify_certificate
from schemesetu.explain import explain
from schemesetu.ontology import FIELD_MAP, coerce_value, normalise_profile
from schemesetu.questioning import Interviewer
from schemesetu.synth import generate_population


class HTTPError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class BrowserAPI:
    def __init__(self, population_size: int = 1000) -> None:
        self.docs = load_all_guidelines("dev")
        self.rules = dict(load_gold_rules("dev"))
        self.population = generate_population(population_size, seed=7)
        self.interviewer = Interviewer(self.rules, self.population, strategy="info_gain")
        self.sessions: dict[str, dict[str, Any]] = {}
        self.versions: list[dict[str, Any]] = []
        self._store = None

    # ---- helpers -------------------------------------------------------------------------
    def _check(self, raw: dict[str, Any], schemes: list[str] | None = None, with_trace: bool = True) -> list[dict]:
        try:
            profile = normalise_profile(raw)
        except ValueError as exc:
            raise HTTPError(422, str(exc)) from exc
        out = []
        for sid in sorted(self.rules):
            if schemes and sid not in schemes:
                continue
            rules = self.rules[sid]
            res = evaluate(rules, profile)
            name = self.docs[sid].short_name if sid in self.docs else sid
            out.append(
                SchemeVerdict(
                    scheme_id=sid,
                    scheme_name=self.docs[sid].title if sid in self.docs else sid,
                    verdict=res.verdict.value,
                    explanation=explain(res, name),
                    missing_fields=res.missing_fields,
                    failed_conditions=res.failed_conditions,
                    rule_digest=res.rule_digest,
                    certificate=issue_certificate(rules, profile, res),
                    trace=res.trace.model_dump(mode="json") if with_trace else None,
                ).model_dump(mode="json")
            )
        return out

    def _question(self, facts: dict[str, Any]) -> dict | None:
        step = self.interviewer.next_question(facts)
        if step is None:
            return None
        spec = FIELD_MAP[step.field]
        return Question(
            field=step.field,
            text=spec.question,
            type=spec.type.value,
            values=list(spec.values),
            unit=spec.unit,
            expected_gain=round(step.gain, 4),
            undecided_schemes=step.undecided,
        ).model_dump(mode="json")

    def _state(self, sid: str) -> dict:
        sess = self.sessions.get(sid)
        if sess is None:
            raise HTTPError(404, "unknown session")
        question = self._question(sess["facts"])
        return {
            "session_id": sid,
            "facts": sess["facts"],
            "asked": sess["asked"],
            "done": question is None,
            "next_question": question,
            "results": self._check(sess["facts"], with_trace=False),
        }

    def _search_store(self):
        if self._store is None:
            from schemesetu.corpus import chunk_guideline
            from schemesetu.retrieval import InMemoryVectorStore, get_embedder

            self._store = InMemoryVectorStore(get_embedder())
            for doc in self.docs.values():
                self._store.add(chunk_guideline(doc))
        return self._store

    # ---- routing -------------------------------------------------------------------------
    def handle(self, method: str, url: str, body: str | None = None) -> str:
        """Return a JSON string: {"status": int, "body": ...}."""
        try:
            payload = json.loads(body) if body else {}
            result = self._route(method.upper(), url, payload)
            return json.dumps({"status": 200, "body": result}, default=str)
        except HTTPError as exc:
            return json.dumps({"status": exc.status, "body": {"detail": exc.detail}})
        except Exception as exc:  # surface unexpected errors to the UI instead of hanging
            return json.dumps({"status": 500, "body": {"detail": f"{type(exc).__name__}: {exc}"}})

    def _route(self, method: str, url: str, body: dict[str, Any]) -> Any:
        parts = urlsplit(url)
        path = parts.path.rstrip("/")
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}

        if method == "GET" and path == "/schemes":
            return [
                {
                    "scheme_id": sid,
                    "name": doc.title,
                    "short_name": doc.short_name,
                    "ministry": doc.ministry,
                    "category": doc.category,
                    "rule_digest": self.rules[sid].digest() if sid in self.rules else None,
                }
                for sid, doc in sorted(self.docs.items())
            ]
        if method == "GET" and (m := re.fullmatch(r"/schemes/([\w-]+)", path)):
            doc = self.docs.get(m.group(1))
            if doc is None:
                raise HTTPError(404, "unknown scheme")
            rules = self.rules.get(doc.scheme_id)
            return {
                "scheme_id": doc.scheme_id,
                "name": doc.title,
                "clauses": [
                    {"section": c.section, "heading": c.heading, "role": section_role(c.heading), "text": c.text}
                    for c in doc.clauses
                ],
                "active_rule": rules.model_dump(mode="json") if rules else None,
            }
        if method == "POST" and path == "/eligibility":
            results = self._check(body.get("profile") or {}, body.get("schemes"))
            return {"summary": dict(Counter(r["verdict"] for r in results)), "results": results}
        if method == "POST" and path == "/certificates/verify":
            cert = body.get("certificate") or {}
            rules = self.rules.get(cert.get("scheme_id"))
            if rules is None:
                return {"valid": False, "reason": "unknown scheme"}
            ok, reason = verify_certificate(rules, cert)
            return {"valid": ok, "reason": reason}
        if method == "POST" and path == "/interview":
            sid = str(uuid.uuid4())
            self.sessions[sid] = {"facts": {}, "asked": []}
            return self._state(sid)
        if method == "GET" and (m := re.fullmatch(r"/interview/([\w-]+)", path)):
            return self._state(m.group(1))
        if method == "POST" and (m := re.fullmatch(r"/interview/([\w-]+)/answer", path)):
            sid = m.group(1)
            sess = self.sessions.get(sid)
            if sess is None:
                raise HTTPError(404, "unknown session")
            field = body.get("field")
            if field not in FIELD_MAP or FIELD_MAP[field].is_derived:
                raise HTTPError(422, f"unknown or derived field {field!r}")
            try:
                value = coerce_value(field, body.get("value"))
            except ValueError as exc:
                raise HTTPError(422, str(exc)) from exc
            sess["facts"] = {**sess["facts"], field: value}
            if field not in sess["asked"]:
                sess["asked"].append(field)
            return self._state(sid)
        if method == "GET" and path == "/search":
            k = min(int(query.get("k", 5)), 20)
            return [h.__dict__ for h in self._search_store().search(query.get("q", ""), k=k)]
        if method == "POST" and path == "/extract":
            return self._extract(body)
        if method == "GET" and path == "/review":
            status = query.get("status", "pending_review")
            return [v for v in reversed(self.versions) if v["status"] == status]
        if method == "POST" and (m := re.fullmatch(r"/review/(\d+)", path)):
            return self._review(int(m.group(1)), body)
        raise HTTPError(404, f"no route for {method} {path}")

    def _extract(self, body: dict[str, Any]) -> dict:
        if body.get("extractor") == "llm":
            raise HTTPError(400, "the LLM compiler needs a model server; it is not available in the browser demo")
        from schemesetu.extraction.pattern import PatternExtractor
        from schemesetu.extraction.pipeline import extract_document

        try:
            doc = load_guideline(body.get("scheme_id") or "", body.get("corpus") or "dev")
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPError(404, "unknown scheme") from exc
        result = extract_document(PatternExtractor(), doc)
        report = result.to_json()
        rule_id = None
        if result.rules is not None:
            rule_id = len(self.versions) + 1
            self.versions.append(
                {
                    "id": rule_id,
                    "scheme_id": doc.scheme_id,
                    "status": "pending_review",
                    "source": result.extractor,
                    "digest": result.scheme_rules().digest(),
                    "min_confidence": result.min_confidence,
                    "rule": result.rules,
                    "report": report,
                    "review_notes": None,
                }
            )
        return {"rule_version_id": rule_id, **report}

    def _review(self, rule_id: int, body: dict[str, Any]) -> dict:
        from schemesetu.dsl import SchemeRules

        version = next((v for v in self.versions if v["id"] == rule_id), None)
        if version is None:
            raise HTTPError(404, "unknown rule version")
        if version["status"] != "pending_review":
            raise HTTPError(409, f"rule version {rule_id} is {version['status']}, not pending_review")
        if body.get("action") == "approve":
            for v in self.versions:
                if v["scheme_id"] == version["scheme_id"] and v["status"] == "approved":
                    v["status"] = "superseded"
            version["status"] = "approved"
            self.rules[version["scheme_id"]] = SchemeRules.model_validate(version["rule"])
            self.interviewer = Interviewer(self.rules, self.population, strategy="info_gain")
        else:
            version["status"] = "rejected"
        version["review_notes"] = body.get("notes")
        return {"id": rule_id, "scheme_id": version["scheme_id"], "status": version["status"]}
