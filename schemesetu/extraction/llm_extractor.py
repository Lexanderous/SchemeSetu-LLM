"""LLM rule compiler (default model: Qwen2.5-7B-Instruct).

Pipeline per scheme:
  1. schema-constrained generation of a rule tree (JSON-schema guided decoding when the
     server supports it, otherwise a validate-and-repair loop),
  2. symbolic validation (ontology types, verbatim citations) with up to N repair rounds,
  3. self-consistency: k extra samples, per-condition agreement is a confidence feature,
  4. an LLM verifier pass that audits each condition against its quote.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from schemesetu.corpus import Guideline, load_gold_rules, load_guideline
from schemesetu.dsl import RuleNode, SchemeRules
from schemesetu.dsl.model import signed_conditions
from schemesetu.evaluation.metrics import canonical_literals
from schemesetu.extraction import prompts
from schemesetu.extraction.verifier import check_condition
from schemesetu.llm import LLMBackend, extract_json

log = logging.getLogger(__name__)


class ExtractionOutput(BaseModel):
    rule: RuleNode


@dataclass
class LLMExtraction:
    rules: SchemeRules | None
    samples: list[SchemeRules] = field(default_factory=list)
    agreement: dict[tuple[str, str, str], float] = field(default_factory=dict)
    verifier: dict[int, bool] = field(default_factory=dict)
    repairs: int = 0
    errors: list[str] = field(default_factory=list)
    raw: list[str] = field(default_factory=list)


def _literal_key(cond, negated: bool) -> tuple[str, str, str]:
    tmp = SchemeRules(scheme_id="tmp", rule={"type": "not", "child": cond} if negated else cond)
    return next(iter(canonical_literals(tmp)))


def citation_errors(rules: SchemeRules, doc: Guideline) -> list[str]:
    errors = []
    for cond, negated in signed_conditions(rules.rule):
        chk = check_condition(cond, negated, doc)
        if chk.hard_failures:
            errors.append(
                f"condition {cond.field} {cond.op.value} {cond.value!r}: quote {cond.citation.quote!r} "
                f"is not a verbatim span of clause {cond.citation.section}"
            )
    return errors


class LLMExtractor:
    def __init__(
        self,
        backend: LLMBackend,
        *,
        n_samples: int = 3,
        sample_temperature: float = 0.7,
        max_repairs: int = 2,
        use_verifier: bool = True,
        few_shot_ids: tuple[str, ...] = ("atal_pension", "pm_ujjwala"),
    ) -> None:
        self.backend = backend
        self.n_samples = n_samples
        self.sample_temperature = sample_temperature
        self.max_repairs = max_repairs
        self.use_verifier = use_verifier
        self.few_shot_ids = few_shot_ids
        self.name = f"llm:{backend.name}"

    def _examples(self, target: str) -> list[tuple[SchemeRules, Guideline]]:
        gold = load_gold_rules("dev")
        ids = [s for s in self.few_shot_ids if s != target]
        if len(ids) < len(self.few_shot_ids):
            ids.append("pmjjby" if target != "pmjjby" else "ignoaps")
        return [(gold[s], load_guideline(s, "dev")) for s in ids]

    def _generate_once(self, doc: Guideline, temperature: float, seed: int, out: LLMExtraction) -> SchemeRules | None:
        messages = prompts.compiler_messages(doc, self._examples(doc.scheme_id))
        schema = ExtractionOutput.model_json_schema()
        for attempt in range(self.max_repairs + 1):
            resp = self.backend.generate(
                messages, json_schema=schema, temperature=temperature, max_tokens=1500, seed=seed
            )
            out.raw.append(resp.text)
            try:
                payload = extract_json(resp.text)
                parsed = ExtractionOutput.model_validate(payload)
                rules = SchemeRules(scheme_id=doc.scheme_id, rule=parsed.rule, extracted_by=self.name)
                errors = citation_errors(rules, doc)
            except (ValueError, ValidationError) as exc:
                rules, errors = None, [str(exc)[:1500]]
            if not errors:
                return rules
            out.errors.extend(errors)
            if attempt < self.max_repairs:
                out.repairs += 1
                messages = messages + [
                    {"role": "assistant", "content": resp.text},
                    {"role": "user", "content": prompts.REPAIR_USER.format(errors="\n".join(f"- {e}" for e in errors))},
                ]
        return rules  # best effort: may still carry citation problems, the verifier will flag them

    def _verify(self, rules: SchemeRules, doc: Guideline) -> dict[int, bool]:
        lines = []
        pairs = list(signed_conditions(rules.rule))
        for i, (cond, negated) in enumerate(pairs):
            polarity = "EXCLUDES applicants for whom" if negated else "REQUIRES"
            lines.append(
                f'{i}. {polarity}: {cond.describe()} | clause {cond.citation.section} | quote: "{cond.citation.quote}"'
            )
        messages = [
            {"role": "system", "content": prompts.VERIFIER_SYSTEM},
            {
                "role": "user",
                "content": prompts.VERIFIER_USER.format(clauses=doc.rule_text(), conditions="\n".join(lines)),
            },
        ]
        try:
            resp = self.backend.generate(messages, temperature=0.0, max_tokens=800)
            data = extract_json(resp.text)
            return {int(v["id"]): bool(v["supported"]) for v in data.get("verdicts", [])}
        except (ValueError, KeyError, TypeError) as exc:
            log.warning("verifier output unusable for %s: %s", doc.scheme_id, exc)
            return {}

    def extract_detailed(self, doc: Guideline) -> LLMExtraction:
        out = LLMExtraction(rules=None)
        primary = self._generate_once(doc, 0.0, seed=0, out=out)
        samples = [primary] if primary else []
        for k in range(1, self.n_samples):
            s = self._generate_once(doc, self.sample_temperature, seed=k, out=out)
            if s is not None:
                samples.append(s)
        out.rules = primary
        out.samples = samples
        if samples:
            literal_sets = [canonical_literals(s) for s in samples]
            all_lits = set().union(*literal_sets)
            out.agreement = {lit: sum(lit in ls for ls in literal_sets) / len(samples) for lit in all_lits}
        if primary is not None and self.use_verifier:
            out.verifier = self._verify(primary, doc)
        return out

    def extract(self, doc: Guideline) -> SchemeRules | None:
        return self.extract_detailed(doc).rules

    def condition_signals(self, result: LLMExtraction) -> list[dict[str, Any]]:
        """Per-condition self-consistency and verifier signals for the confidence model."""
        if result.rules is None:
            return []
        signals = []
        for i, (cond, negated) in enumerate(signed_conditions(result.rules.rule)):
            lit = _literal_key(cond, negated)
            signals.append(
                {
                    "sample_agreement": result.agreement.get(lit, 0.0),
                    "llm_verifier": (1.0 if result.verifier.get(i, True) else 0.0) if result.verifier else 0.5,
                }
            )
        return signals


def dump_raw(result: LLMExtraction) -> str:
    return json.dumps({"repairs": result.repairs, "errors": result.errors, "raw": result.raw}, indent=2)
