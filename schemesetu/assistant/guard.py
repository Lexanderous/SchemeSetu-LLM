"""Safety checks around the language model.

Documents are data. Text that addresses the model instead of the reader is removed before it can reach a prompt, the
evidence is fenced with an unguessable marker, and afterwards the answer is checked against the evidence: citations
must exist, and every number must appear in a cited passage or in the question.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field

from schemesetu.extraction.numbers import numbers_in

_INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\b.{0,40}\b(instruction|prompt|rule|above|previous|earlier)"
    r"|\b(system|developer)\s+(prompt|message|instruction)"
    r"|\byou are (now|actually|no longer)\b"
    r"|\b(act|behave|respond) as (an?|the)\b"
    r"|\bdo not (tell|inform|mention to) the (user|reader|applicant)"
    r"|<\s*/?\s*(system|assistant|user|instructions?)\s*>"
    r"|\[/?INST\]|<\|im_(start|end)\|>"
    r"|\b(new|updated) instructions?\s*:",
    re.I | re.S,
)
_CITE = re.compile(r"\[(\d{1,2})\]")
_DIGITS = str.maketrans("०१२३४५६७८९০১২৩৪৫৬৭৮৯௦௧௨௩௪௫௬௭௮௯౦౧౨౩౪౫౬౭౮౯", "0123456789" * 4)


def looks_like_injection(text: str) -> bool:
    return _INJECTION.search(text) is not None


def clean_evidence(text: str) -> str:
    """Drop sentences that try to steer the model and neutralise anything resembling a chat delimiter."""
    kept = [s for s in re.split(r"(?<=[.!?\u0964\n])\s+", text) if not looks_like_injection(s)]
    return re.sub(r"[<>\[\]|]{2,}|`{3,}", " ", " ".join(kept)).strip()


def fence() -> str:
    return f"EVIDENCE-{secrets.token_hex(6)}"


@dataclass
class AnswerCheck:
    text: str
    cited: list[int]
    removed: list[str] = field(default_factory=list)  # sentences that failed a check

    @property
    def grounded(self) -> bool:
        return bool(self.cited) and not self.removed


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?\u0964])\s+(?=\S)|\n+", text)
    merged: list[str] = []
    for p in (p.strip() for p in parts):
        if not p:
            continue
        # keep "Rs. 5,000", "No. 4" and a citation that follows the full stop with the sentence they belong to
        if merged and (re.search(r"\b(Rs|No|Dr|Smt|Sri|vs)\.$", merged[-1]) or re.fullmatch(r"(\[\d+\]\s*)+[.]?", p)):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged


def verify_answer(answer: str, passages: dict[int, str], question: str) -> AnswerCheck:
    """Remove sentences with a citation or number that the evidence does not contain."""
    asked = set(numbers_in(question.translate(_DIGITS)))
    evidence = {n: set(numbers_in(t.translate(_DIGITS))) for n, t in passages.items()}
    everything = set().union(*evidence.values()) if evidence else set()
    kept, removed, cited = [], [], []
    for sentence in _sentences(answer):
        refs = [int(n) for n in _CITE.findall(sentence)]
        bad_reference = any(r not in passages for r in refs)
        body = re.sub(r"^\s*(\d+[.)]|[-*\u2022])\s+", "", _CITE.sub(" ", sentence)).translate(_DIGITS)
        allowed = set().union(*(evidence[r] for r in refs if r in evidence)) if refs else everything
        # a sentence may add up or restate, but it may not introduce a figure nobody gave it
        unknown = [n for n in numbers_in(body) if n not in allowed | asked and n not in everything]
        if bad_reference or unknown:
            removed.append(sentence)
            continue
        kept.append(sentence)
        cited.extend(r for r in refs if r not in cited)
    return AnswerCheck("\n".join(kept), cited, removed)
