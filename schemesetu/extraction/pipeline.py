"""Rule compilation pipeline: extract -> verify -> score -> triage."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from schemesetu.corpus import Guideline, load_all_guidelines, section_role
from schemesetu.dsl import SchemeRules
from schemesetu.dsl.model import signed_conditions
from schemesetu.extraction.confidence import ConfidenceModel, default_model
from schemesetu.extraction.llm_extractor import LLMExtractor
from schemesetu.extraction.numbers import numbers_in
from schemesetu.extraction.verifier import check_condition, has_cue
from schemesetu.ontology import FIELDS


def _is_substantive(text: str) -> bool:
    """A clause that mentions an ontology concept or a number states a checkable requirement."""
    low = text.lower()
    return bool(numbers_in(low)) or any(has_cue(cue, low) for f in FIELDS for cue in f.cues)


@dataclass
class ClauseReport:
    field: str
    op: str
    value: Any
    negated: bool
    section: str
    quote: str
    confidence: float
    accepted: bool
    hard_failures: list[str]
    features: dict[str, float]


@dataclass
class SchemeExtraction:
    scheme_id: str
    extractor: str
    status: str  # auto_approved | needs_review | failed
    min_confidence: float | None
    rules: dict[str, Any] | None
    clauses: list[ClauseReport] = field(default_factory=list)
    uncovered_clauses: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def scheme_rules(self) -> SchemeRules | None:
        return SchemeRules.model_validate(self.rules) if self.rules else None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def extract_document(extractor: Any, doc: Guideline, model: ConfidenceModel | None = None) -> SchemeExtraction:
    model = model or default_model()
    signals: list[dict[str, float]] = []
    notes: list[str] = []
    if isinstance(extractor, LLMExtractor):
        detailed = extractor.extract_detailed(doc)
        rules = detailed.rules
        signals = extractor.condition_signals(detailed)
        notes = [f"repairs={detailed.repairs}"] + detailed.errors[:5]
    else:
        rules = extractor.extract(doc)
    rule_clauses = [
        c.section
        for c in doc.clauses
        if section_role(c.heading) in ("eligibility", "exclusion") and _is_substantive(c.text)
    ]
    if rules is None:
        return SchemeExtraction(
            doc.scheme_id,
            extractor.name,
            "failed",
            None,
            None,
            uncovered_clauses=rule_clauses,
            notes=notes + ["no rule produced"],
        )

    clauses: list[ClauseReport] = []
    for i, (cond, negated) in enumerate(signed_conditions(rules.rule)):
        extra = signals[i] if i < len(signals) else {}
        chk = check_condition(cond, negated, doc, **extra)
        conf = model.predict(chk.features)
        clauses.append(
            ClauseReport(
                field=cond.field,
                op=cond.op.value,
                value=cond.value,
                negated=negated,
                section=cond.citation.section,
                quote=cond.citation.quote,
                confidence=round(conf, 4),
                accepted=conf >= model.threshold and not chk.hard_failures,
                hard_failures=chk.hard_failures,
                features=chk.features,
            )
        )
    # Coverage: every eligibility / exclusion clause must be cited by at least one condition,
    # otherwise a requirement may have been silently dropped (a recall error no per-condition
    # score can see).
    cited = {c.section for c in clauses}
    uncovered = [s for s in rule_clauses if s not in cited]
    min_conf = min(c.confidence for c in clauses)
    status = "auto_approved" if all(c.accepted for c in clauses) and not uncovered else "needs_review"
    if uncovered:
        notes.append(f"clauses not covered by any condition: {', '.join(uncovered)}")
    return SchemeExtraction(
        doc.scheme_id,
        extractor.name,
        status,
        round(min_conf, 4),
        rules.model_dump(mode="json"),
        clauses,
        uncovered,
        notes,
    )


def run_extraction(
    extractor: Any, corpus: str = "dev", model: ConfidenceModel | None = None, out_dir: Path | None = None
) -> dict[str, SchemeExtraction]:
    results = {sid: extract_document(extractor, doc, model) for sid, doc in load_all_guidelines(corpus).items()}
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        for sid, res in results.items():
            if res.rules:
                (out_dir / f"{sid}.json").write_text(json.dumps(res.rules, indent=2) + "\n")
        (out_dir / "_report.json").write_text(
            json.dumps({sid: r.to_json() for sid, r in results.items()}, indent=2, default=str) + "\n"
        )
    return results
