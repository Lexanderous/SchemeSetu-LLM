"""Query understanding: language, scheme mentions and cross-language term expansion."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from schemesetu.corpus import DATA_DIR
from schemesetu.knowledge.parsing import detect_language
from schemesetu.knowledge.rerank import tokenize


@lru_cache(maxsize=1)
def glossary() -> dict[str, dict[str, list[str]]]:
    return json.loads((DATA_DIR / "glossary.json").read_text(encoding="utf-8"))


@dataclass
class QueryPlan:
    text: str
    language: str
    scheme_ids: list[str] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)
    terms: dict[str, float] = field(default_factory=dict)  # sparse terms with weights
    english: str = ""  # query as seen by monolingual components


def _contains(text: str, term: str) -> bool:
    if term.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(term)}s?(?![a-z0-9])", text) is not None
    return term in text  # Indic scripts attach case endings to the word, so match the stem anywhere


def analyse(query: str, aliases: dict[str, list[str]], expand: bool = True) -> QueryPlan:
    """`aliases` maps scheme ids to the names people use for them."""
    low = query.lower()
    plan = QueryPlan(query, detect_language(query))
    hits: list[tuple[int, str]] = []
    for sid, names in aliases.items():
        best = max((len(n) for n in names if _contains(low, n.lower())), default=0)
        if best:
            hits.append((best, sid))
    # the longest alias wins: "PMAY-G" must not also select a scheme whose alias is "PMAY"
    if hits:
        longest = max(h[0] for h in hits)
        plan.scheme_ids = sorted(sid for n, sid in hits if n >= 0.6 * longest)
    plan.terms = {t: 1.0 for t in tokenize(query)}
    english: list[str] = []
    for concept, terms in glossary().items():
        if any(_contains(low, t.lower()) for group in terms.values() for t in group):
            plan.concepts.append(concept)
            english.append(terms["en"][0])
            if expand:
                own = {t for phrase in terms["en"] for t in tokenize(phrase)}
                for t in own:
                    # in another language the English gloss *is* the query; in English it is only a synonym
                    plan.terms.setdefault(t, 0.9 if plan.language != "en" else 0.3)
    plan.english = query if plan.language == "en" else " ".join([*re.findall(r"[A-Za-z0-9\-]+", query), *english])
    return plan
