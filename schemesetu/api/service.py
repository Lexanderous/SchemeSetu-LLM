"""Application service: builds the components and holds the state they share."""

from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Callable
from typing import Any

from schemesetu.accounts import Accounts
from schemesetu.analytics import Analytics
from schemesetu.api.schemas import Question, SchemeVerdict
from schemesetu.assistant.service import Assistant
from schemesetu.catalog import Catalog, as_guideline
from schemesetu.config import Settings
from schemesetu.corpus import Guideline, load_all_guidelines, parse_guideline
from schemesetu.db import Repository
from schemesetu.documents.service import DocumentService
from schemesetu.dsl import SchemeRules
from schemesetu.engine import certificate_message, evaluate, issue_certificate, verify_certificate
from schemesetu.explain import explain, explain_with_llm
from schemesetu.jobs import JobQueue
from schemesetu.knowledge.chunking import chunk_corpus_guideline
from schemesetu.knowledge.index import KnowledgeBase
from schemesetu.knowledge.retrieval import HybridRetriever
from schemesetu.llm import backend_from_env
from schemesetu.ontology import FIELD_MAP, normalise_profile
from schemesetu.questioning import Interviewer
from schemesetu.recommend import Recommender
from schemesetu.security import RateLimiter, keyring, load_keyring
from schemesetu.synth import generate_population
from schemesetu.tracker import Tracker

log = logging.getLogger(__name__)
MAINTENANCE_INTERVAL_S = 6 * 3600


class Metrics:
    def __init__(self) -> None:
        self.counters: Counter[str] = Counter()
        self.lock = threading.Lock()

    def inc(self, name: str, n: int = 1) -> None:
        with self.lock:
            self.counters[name] += n

    def render(self) -> str:
        lines = []
        with self.lock:
            for key, value in sorted(self.counters.items()):
                name, _, labels = key.partition("|")
                metric = f"schemesetu_{name}"
                lines.append(f"{metric}{{{labels}}} {value}" if labels else f"{metric} {value}")
        return "\n".join(lines) + "\n"


class SchemeSetuService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.metrics = Metrics()
        self.limiter = RateLimiter(settings.rate_limits)
        self.live = settings.seed_corpus == "catalog"
        self.docs: dict[str, Guideline] = {}
        self.entries: dict[str, dict[str, Any]] = {}
        self.rules: dict[str, SchemeRules] = {}
        self.interviewer: Interviewer | None = None
        self.recommender: Recommender | None = None
        self.population: list[dict[str, Any]] = []
        self.llm: Any = None
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

        load_keyring(settings)
        self.repo = Repository(settings)
        session = self.repo.Session
        self.accounts = Accounts(session, settings)
        self.analytics = Analytics(session)
        self.catalog = Catalog(session)
        self.tracker = Tracker(session)
        self.jobs = JobQueue(session, settings.jobs)
        self.documents = DocumentService(session, settings, self.jobs)
        self.kb = KnowledgeBase(session, self.repo.engine.dialect.name, settings.embedder)
        self.retriever = HybridRetriever(self.kb, settings.reranker, str(settings.model_dir))
        self.assistant = Assistant(session, self.retriever)
        self.repo.search_backend = self.retriever
        self.jobs.register("reindex", lambda _payload: self.kb.reindex())
        self.jobs.register("maintenance", lambda _payload: self.maintenance())

    # ---- lifecycle -----------------------------------------------------------------------------------
    def start(self) -> None:
        self.repo.init()
        if self.live:
            self.catalog.seed()
        self.accounts.ensure_admin()
        self.population = generate_population(self.settings.population_size, seed=7, extended=self.live)
        try:
            self.llm = backend_from_env()
        except Exception as exc:  # a bad model setting should not take the service down
            log.warning("LLM backend disabled: %s", exc)
        self.assistant.llm = self.llm
        self.reload_rules()
        if self.kb.active_index() is None:
            self.kb.reindex()  # first start: nothing to serve from yet, so wait for it
        elif self.kb.needs_reindex():
            self.jobs.submit("reindex", {})  # model changed: search stays up on the sparse index meanwhile
        self.jobs.resume()
        self._schedule_maintenance()

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self.jobs.close()

    def _schedule_maintenance(self) -> None:
        self.jobs.submit("maintenance", {})
        if self.settings.jobs == "thread":
            self._timer = threading.Timer(MAINTENANCE_INTERVAL_S, self._schedule_maintenance)
            self._timer.daemon = True
            self._timer.start()

    def maintenance(self) -> dict[str, Any]:
        """Apply retention limits."""
        guests = self.accounts.expired_guests()
        for user_id in guests:
            self.delete_user(user_id)
        return {"guests": len(guests), "documents": self.documents.purge_expired(), **self.accounts.purge_sessions()}

    def delete_user(self, user_id: str) -> None:
        self.documents.delete_all(user_id)  # files first: the rows say where they are
        self.accounts.delete_user(user_id)

    def reload_rules(self) -> None:
        """Refresh everything derived from the catalogue and the approved rules."""
        rules = self.repo.active_rules()
        if self.live:
            entries = self.catalog.entries()
            docs = {sid: as_guideline(e) for sid, e in entries.items()}
            rules = {sid: r for sid, r in rules.items() if entries.get(sid, {}).get("status", "active") == "active"}
        else:
            entries = {}
            docs = load_all_guidelines(self.settings.seed_corpus)
        interviewer = Interviewer(rules, self.population, strategy="info_gain")
        recommender = Recommender(entries, rules, self.population) if entries else None
        with self._lock:
            self.entries, self.docs, self.rules = entries, docs, rules
            self.interviewer, self.recommender = interviewer, recommender
            self.assistant.entries = entries
            self.retriever.aliases = (
                {sid: e["aliases"] for sid, e in entries.items()}
                if entries
                else {sid: [d.short_name] for sid, d in docs.items()}
            )
        self._sync_knowledge()
        log.info("loaded %d active rule sets", len(rules))

    def _sync_knowledge(self) -> None:
        """Keep the knowledge-base copy of each catalogue summary in step with the catalogue."""
        for sid, doc in self.docs.items():
            e = self.entries.get(sid)
            source = e["sources"][0] if e else None
            self.kb.add_source(
                {
                    "key": f"summary/{sid}",
                    "scheme_id": sid,
                    "title": f"{doc.title}: SchemeSetu summary",
                    "source_type": "guideline",
                    "publisher": f"SchemeSetu, from: {source['publisher']}" if source else "SchemeSetu",
                    "url": source["url"] if source else None,
                    "level": e["level"] if e else "central",
                    "state": e["state"] if e else None,
                    "reliability": "summary",
                    "last_verified_on": _as_date(e["last_verified_on"]) if e else None,
                },
                chunk_corpus_guideline(doc, e["aliases"] if e else None),
            )

    # ---- eligibility -------------------------------------------------------------------------------------
    def scheme_name(self, sid: str) -> str:
        doc = self.docs.get(sid)
        return doc.title if doc else sid

    def check(
        self,
        raw_profile: dict[str, Any],
        schemes: list[str] | None = None,
        with_trace: bool = True,
        llm_explain: bool = False,
        audit: bool = True,
    ) -> list[SchemeVerdict]:
        profile = normalise_profile(raw_profile)
        out: list[SchemeVerdict] = []
        certs = []
        for sid in sorted(self.rules):
            if schemes and sid not in schemes:
                continue
            rules = self.rules[sid]
            res = evaluate(rules, profile)
            cert = self.sign(issue_certificate(rules, profile, res))
            certs.append(cert)
            name = self.docs[sid].short_name if sid in self.docs else sid
            text = explain(res, name)
            if llm_explain and self.llm is not None:
                try:
                    text = explain_with_llm(self.llm, res, name)
                except Exception as exc:  # pragma: no cover
                    log.warning("LLM explanation failed, using template: %s", exc)
            out.append(
                SchemeVerdict(
                    scheme_id=sid,
                    scheme_name=self.scheme_name(sid),
                    verdict=res.verdict.value,
                    explanation=text,
                    missing_fields=res.missing_fields,
                    failed_conditions=res.failed_conditions,
                    rule_digest=res.rule_digest,
                    certificate=cert,
                    trace=res.trace.model_dump(mode="json") if with_trace else None,
                )
            )
            self.metrics.inc(f'verdicts_total|verdict="{res.verdict.value}"')
        if audit and certs:
            self.repo.audit(certs)
        return out

    @staticmethod
    def sign(certificate: dict[str, Any]) -> dict[str, Any]:
        return {**certificate, "signature": keyring().sign(certificate_message(certificate))}

    def verify(self, certificate: dict[str, Any]) -> tuple[bool, str, bool]:
        """(valid, reason, issued by this server)."""
        sid = certificate.get("scheme_id")
        signature = certificate.get("signature")
        ours = isinstance(signature, str) and keyring().verify(certificate_message(certificate), signature)
        if sid not in self.rules:
            return False, f"unknown scheme {sid!r}", ours
        ok, reason = verify_certificate(self.rules[sid], certificate)
        if ok and signature is not None and not ours:
            return False, "the signature is not from this server", False
        return ok, reason, ours

    # ---- interview ---------------------------------------------------------------------------------------
    def next_question(self, facts: dict[str, Any], skip: frozenset[str] = frozenset()) -> Question | None:
        assert self.interviewer is not None
        step = self.interviewer.next_question(facts, skip)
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
        )

    # ---- extraction --------------------------------------------------------------------------------------
    def compile(self, extractor_name: str, doc: Guideline):
        # imported here so that serving citizens never needs scikit-learn's estimators
        from schemesetu.extraction.llm_extractor import LLMExtractor
        from schemesetu.extraction.pattern import PatternExtractor
        from schemesetu.extraction.pipeline import extract_document

        if extractor_name == "llm":
            if self.llm is None:
                raise RuntimeError("no LLM backend configured (set SCHEMESETU_LLM_BACKEND)")
            extractor: Any = LLMExtractor(self.llm)
        else:
            extractor = PatternExtractor()
        result = extract_document(extractor, doc)
        self.metrics.inc(f'extractions_total|status="{result.status}"')
        return result

    @staticmethod
    def parse_new_document(scheme_id: str, title: str | None, text: str) -> Guideline:
        raw = text if text.lstrip().startswith("#") else f"# {title or scheme_id}\n\n{text}"
        return parse_guideline(scheme_id, raw)

    # ---- recommendations ---------------------------------------------------------------------------------
    def recommend(self, facts: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
        if self.recommender is None:
            raise RuntimeError("recommendations need the live catalogue")
        have = self.documents.confirmed_kinds(user_id) if user_id else set()
        out = self.recommender.recommend(facts, have)
        for r in out["results"]:
            r["certificate"] = self.sign(r["certificate"])
        return out

    def chat_verdicts(self, user_id: str) -> Callable[[list[str] | None, dict[str, Any]], list[dict[str, Any]]]:
        """Eligibility cards for the assistant: the saved profile, plus facts stated in the question itself."""

        def cards(scheme_ids: list[str] | None, said: dict[str, Any]) -> list[dict[str, Any]]:
            facts = {**self.accounts.profile(user_id)[0], **said}
            results = self.recommend(facts, user_id)["results"]
            if scheme_ids:
                results = [r for r in results if r["scheme_id"] in scheme_ids]
            elif facts:
                # Open questions are normal here, so also show schemes where something specific already fits.
                likely = [
                    r
                    for r in results
                    if r["group"] == "needs_info"
                    and any(c["outcome"] == "passed" and c["needed"] for c in r["conditions"])
                ]
                likely.sort(key=lambda r: (-r["factors"]["relevance"], len(r["missing_fields"]), -r["score"]))
                results = ([r for r in results if r["group"] == "eligible"][:4] + likely)[:5]
            else:
                results = []
            keys = "scheme_id name group summary missing_fields conditions".split()
            return [{k: r[k] for k in keys} for r in results]

        return cards


def _as_date(value: Any):
    from datetime import date

    return date.fromisoformat(value) if isinstance(value, str) else value
