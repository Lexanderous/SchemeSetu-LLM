"""Explanation faithfulness checker.

An explanation is faithful when every checkable claim it makes is backed by the
engine's proof: the verdict it states matches the engine's verdict, every clause it
cites appears in the rule that decided the case, and every number it mentions is a
threshold in the rule, a fact from the applicant's profile, or a number in a cited
clause. The checker works on any free text, so it scores template explanations,
LLM paraphrases and the outputs of the RAG / long-context baselines alike.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from schemesetu.corpus import Guideline
from schemesetu.engine import EligibilityResult, TraceNode, Verdict
from schemesetu.extraction.numbers import numbers_in

_CITE = re.compile(r"\[(\d+\.\d+)\]|(?:clause|section)\s+(\d+\.\d+)", re.I)
_NEG_VERDICT = re.compile(r"\b(?:not|n't)\b[^.]{0,30}\beligible\b|\bineligible\b|\bdo(?:es)? not qualify", re.I)
_NEED_VERDICT = re.compile(r"more information|need to know|cannot (?:yet )?(?:be )?decide|please answer|unknown", re.I)


@dataclass
class SentenceCheck:
    sentence: str
    issues: list[str] = field(default_factory=list)


@dataclass
class FaithfulnessReport:
    faithful: bool
    sentences: list[SentenceCheck]

    @property
    def issues(self) -> list[str]:
        return [i for s in self.sentences for i in s.issues]

    @property
    def sentence_score(self) -> float:
        if not self.sentences:
            return 1.0
        return sum(not s.issues for s in self.sentences) / len(self.sentences)


def _walk(node: TraceNode):
    yield node
    for c in node.children:
        yield from _walk(c)


def _stated_verdict(sentence: str) -> Verdict | None:
    if _NEED_VERDICT.search(sentence):
        return Verdict.NEEDS_MORE_INFO
    if _NEG_VERDICT.search(sentence):
        return Verdict.NOT_ELIGIBLE
    if re.search(r"\b(you|applicant|they|she|he)\b.*\b(is|are|appear|appears|seem)\b.*\beligible\b", sentence, re.I):
        return Verdict.ELIGIBLE
    return None


def check_faithfulness(
    text: str, result: EligibilityResult, profile: dict, doc: Guideline | None = None
) -> FaithfulnessReport:
    leaves = [n for n in _walk(result.trace) if n.type == "condition"]
    rule_sections = {n.section for n in leaves}
    allowed_numbers: set[float] = set()
    for n in leaves:
        for v in n.expected if isinstance(n.expected, list) else [n.expected]:
            if isinstance(v, int | float) and not isinstance(v, bool):
                allowed_numbers.add(float(v))
    for v in profile.values():
        if isinstance(v, int | float) and not isinstance(v, bool):
            allowed_numbers.add(float(v))
    if doc is not None:
        allowed_numbers.update(numbers_in(doc.title))
        for sec in rule_sections:
            allowed_numbers.update(numbers_in(doc.section_text(sec)))

    checks: list[SentenceCheck] = []
    for raw in re.split(r"(?<=[.!?])\s+", text.strip()):
        sentence = raw.strip()
        if not sentence:
            continue
        chk = SentenceCheck(sentence)
        stated = _stated_verdict(sentence)
        if stated is not None and stated is not result.verdict:
            chk.issues.append(f"states {stated.value} but engine verdict is {result.verdict.value}")
        for m in _CITE.finditer(sentence):
            sec = m.group(1) or m.group(2)
            if sec not in rule_sections:
                chk.issues.append(f"cites clause {sec}, which is not part of the deciding rule")
        stripped = _CITE.sub(" ", sentence)
        for num in numbers_in(stripped):
            if num not in allowed_numbers and not any(abs(num - a) < 1e-6 for a in allowed_numbers):
                chk.issues.append(f"mentions {num:g}, which is not a rule threshold, profile fact or cited number")
                break
        checks.append(chk)
    return FaithfulnessReport(faithful=all(not c.issues for c in checks), sentences=checks)
