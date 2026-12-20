"""End-to-end LLM baselines that decide eligibility directly from text (no rule engine).

* RAGBaseline: retrieves the top-k guideline chunks for the question and asks the LLM.
* LongContextBaseline: puts all 18 guideline documents in the context window and asks
  for every verdict in one call.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from schemesetu.corpus import Guideline
from schemesetu.extraction import prompts
from schemesetu.llm import LLMBackend, extract_json
from schemesetu.retrieval import InMemoryVectorStore

log = logging.getLogger(__name__)

_VERDICTS = {"eligible", "not_eligible", "needs_more_info"}


def normalise_verdict(raw: Any) -> str:
    v = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if v in _VERDICTS:
        return v
    if "more" in v or "unknown" in v or "insufficient" in v:
        return "needs_more_info"
    if "not" in v or "ineligible" in v:
        return "not_eligible"
    if "eligible" in v:
        return "eligible"
    return "needs_more_info"


def profile_text(profile: dict[str, Any]) -> str:
    return "\n".join(f"- {k}: {v}" for k, v in sorted(profile.items()) if k != "monthly_income")


class RAGBaseline:
    name = "plain_rag"

    def __init__(self, backend: LLMBackend, store: InMemoryVectorStore, k: int = 4) -> None:
        self.backend = backend
        self.store = store
        self.k = k

    def decide(self, profile: dict[str, Any], doc: Guideline) -> tuple[str, str, list[str]]:
        query = f"Who is eligible for {doc.title}? eligibility conditions and exclusions"
        hits = self.store.search(query, k=self.k)
        context = "\n".join(f"[{h.section}] ({h.scheme_id}) {h.text}" for h in hits)
        messages = [
            {"role": "system", "content": prompts.BASELINE_SYSTEM},
            {
                "role": "user",
                "content": prompts.BASELINE_USER.format(
                    context=context, profile=profile_text(profile), scheme=doc.title
                ),
            },
        ]
        try:
            data = extract_json(self.backend.generate(messages, temperature=0.0, max_tokens=400).text)
            return normalise_verdict(data.get("verdict")), str(data.get("explanation", "")), [h.chunk_id for h in hits]
        except (ValueError, AttributeError) as exc:
            log.warning("RAG baseline output unusable: %s", exc)
            return "needs_more_info", "", [h.chunk_id for h in hits]


class LongContextBaseline:
    name = "long_context"

    def __init__(self, backend: LLMBackend) -> None:
        self.backend = backend

    def decide_all(self, profile: dict[str, Any], docs: dict[str, Guideline]) -> dict[str, tuple[str, str]]:
        corpus = "\n\n".join(f"=== scheme_id: {sid} ===\n{doc.raw}" for sid, doc in sorted(docs.items()))
        messages = [
            {"role": "system", "content": prompts.LONG_CONTEXT_SYSTEM},
            {
                "role": "user",
                "content": f"{corpus}\n\nApplicant profile (fields not listed are unknown):\n"
                f"{profile_text(profile)}\n\nScheme ids: {json.dumps(sorted(docs))}",
            },
        ]
        out: dict[str, tuple[str, str]] = {sid: ("needs_more_info", "") for sid in docs}
        try:
            data = extract_json(self.backend.generate(messages, temperature=0.0, max_tokens=3000).text)
            for sid, item in (data.get("results") or {}).items():
                if sid in out and isinstance(item, dict):
                    out[sid] = (normalise_verdict(item.get("verdict")), str(item.get("explanation", "")))
        except (ValueError, AttributeError) as exc:
            log.warning("long-context baseline output unusable: %s", exc)
        return out
