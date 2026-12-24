"""Rerankers score (query, passage) pairs in [0, 1] so a threshold means the same thing across queries."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np

_TOKEN = re.compile(r"[a-z0-9]+|[\u0900-\u0d7f\u200c\u200d]+")
STOPWORDS = frozenset(
    "a an and are as at be by can do does for from get has have how i if in into is it its me my no not of on or our "
    "scheme schemes should so that the their there these they this to under was we what when where which who whom "
    "will with would you your yojana tell about please need any am give say says "
    "क्या है हैं के लिए का की को में से कौन कैसे और मुझे मेरी मेरा होनी चाहिए कितनी कितना "
    "কি কী জন্য কে কত এবং আমার আমি পাবে পাব করতে করব হবে কীভাবে কিভাবে".split()
)


def tokenize(text: str) -> list[str]:
    """Lower-cased tokens with a light English plural/participle stem, so 'widows' meets 'widow'."""
    out = []
    for tok in _TOKEN.findall(text.lower()):
        if tok in STOPWORDS:
            continue
        if tok.isascii() and len(tok) > 4:
            for suffix, keep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", "e"), ("s", "")):
                if tok.endswith(suffix) and not tok.endswith("ss") and len(tok) - len(suffix) >= 3:
                    tok = tok[: -len(suffix)] + keep
                    break
        out.append(tok)
    return out


class Reranker(Protocol):
    name: str
    threshold: float

    def score(self, query: str, passages: list[str]) -> list[float]: ...


class LexicalReranker:
    """Share of the query's informative weight that a passage covers.

    A transparent fallback for machines without the cross-encoder. Rare query terms count for more than common
    ones, so matching 'widow' matters more than matching 'pension'.
    """

    name = "lexical-coverage"
    threshold = 0.34

    def __init__(self, idf: Callable[[str], float]) -> None:
        self.idf = idf

    def score(self, query: str, passages: list[str]) -> list[float]:
        terms = list(dict.fromkeys(tokenize(query)))
        weights = {t: self.idf(t) for t in terms}
        total = sum(weights.values()) or 1.0
        out = []
        for p in passages:
            tf = Counter(tokenize(p))
            out.append(sum(w * min(1.0, 0.75 + 0.125 * tf[t]) for t, w in weights.items() if tf[t]) / total)
        return out


class CrossEncoderReranker:  # pragma: no cover - needs model files
    """BAAI/bge-reranker-v2-m3 as int8 ONNX: reads query and passage together, in any language pair."""

    name = "bge-reranker-v2-m3-int8"
    threshold = 0.02

    def __init__(self, model_dir: Path) -> None:
        from schemesetu.retrieval.embedder import OnnxModel

        self.model = OnnxModel(model_dir / "bge-reranker-v2-m3", "model_int8.onnx", 512)

    def score(self, query: str, passages: list[str]) -> list[float]:
        out: list[float] = []
        for start in range(0, len(passages), 8):
            logits = self.model.run([(query, p) for p in passages[start : start + 8]])[0][:, 0]
            out.extend(float(x) for x in 1 / (1 + np.exp(-logits)))
        return out


@lru_cache(maxsize=2)
def get_cross_encoder(model_dir: str) -> CrossEncoderReranker:  # pragma: no cover - needs model files
    return CrossEncoderReranker(Path(model_dir))


class BM25:
    """Okapi BM25 over an in-memory term index (SQLite, and IDF statistics for the lexical reranker)."""

    def __init__(self, docs: dict[int, str], k1: float = 1.4, b: float = 0.6) -> None:
        self.k1, self.b = k1, b
        self.tf = {i: Counter(tokenize(t)) for i, t in docs.items()}
        self.length = {i: sum(c.values()) for i, c in self.tf.items()}
        self.avg = sum(self.length.values()) / max(1, len(self.length))
        self.df: Counter[str] = Counter()
        for counts in self.tf.values():
            self.df.update(counts.keys())
        self.n = len(docs)

    def idf(self, term: str) -> float:
        return math.log(1 + (self.n - self.df[term] + 0.5) / (self.df[term] + 0.5))

    def search(self, terms: dict[str, float], allowed: set[int] | None, k: int) -> list[tuple[int, float]]:
        scores = []
        for i, tf in self.tf.items():
            if allowed is not None and i not in allowed:
                continue
            s = 0.0
            for t, boost in terms.items():
                if f := tf.get(t):
                    norm = self.k1 * (1 - self.b + self.b * self.length[i] / (self.avg or 1))
                    s += boost * self.idf(t) * f * (self.k1 + 1) / (f + norm)
            if s > 0:
                scores.append((i, s))
        return sorted(scores, key=lambda x: (-x[1], x[0]))[:k]
