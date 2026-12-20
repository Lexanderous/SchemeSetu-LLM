"""Application service: glues the repository, engine, interviewer and extractors together."""

from __future__ import annotations

import logging
import threading
from collections import Counter
from typing import Any

from schemesetu.api.schemas import Question, SchemeVerdict
from schemesetu.config import Settings
from schemesetu.corpus import Guideline, load_all_guidelines, parse_guideline
from schemesetu.db import Repository
from schemesetu.dsl import SchemeRules
from schemesetu.engine import evaluate, issue_certificate, verify_certificate
from schemesetu.explain import explain, explain_with_llm
from schemesetu.extraction.llm_extractor import LLMExtractor
from schemesetu.extraction.pattern import PatternExtractor
from schemesetu.extraction.pipeline import extract_document
from schemesetu.llm import backend_from_env
from schemesetu.ontology import FIELD_MAP, normalise_profile
from schemesetu.questioning import Interviewer
from schemesetu.synth import generate_population

log = logging.getLogger(__name__)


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
        self.repo = Repository(settings)
        self.metrics = Metrics()
        self.docs: dict[str, Guideline] = {}
        self.rules: dict[str, SchemeRules] = {}
        self.interviewer: Interviewer | None = None
        self.population: list[dict[str, Any]] = []
        self.llm = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self.repo.init()
        self.docs = load_all_guidelines(self.settings.seed_corpus)
        self.population = generate_population(self.settings.population_size, seed=7)
        try:
            self.llm = backend_from_env()
        except Exception as exc:  # pragma: no cover - misconfiguration should not kill the API
            log.warning("LLM backend disabled: %s", exc)
            self.llm = None
        self.reload_rules()

    def reload_rules(self) -> None:
        with self._lock:
            self.rules = self.repo.active_rules()
            self.interviewer = Interviewer(self.rules, self.population, strategy="info_gain")
        log.info("loaded %d active rule sets", len(self.rules))

    # ---- eligibility -------------------------------------------------------------------------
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
            cert = issue_certificate(rules, profile, res)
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

    def verify(self, certificate: dict[str, Any]) -> tuple[bool, str]:
        sid = certificate.get("scheme_id")
        if sid not in self.rules:
            return False, f"unknown scheme {sid!r}"
        return verify_certificate(self.rules[sid], certificate)

    # ---- interview ---------------------------------------------------------------------------
    def next_question(self, facts: dict[str, Any]) -> Question | None:
        assert self.interviewer is not None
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
        )

    # ---- extraction --------------------------------------------------------------------------
    def compile(self, extractor_name: str, doc: Guideline):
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
