"""Hybrid retrieval.

    query -> analysis (language, scheme mentions, glossary expansion)
          -> dense top-N  (pgvector HNSW, or an in-memory matrix on SQLite)
          -> sparse top-N (PostgreSQL full-text search, or BM25 on SQLite)
          -> reciprocal rank fusion, weighted by source reliability
          -> rerank (cross-encoder, or lexical coverage without model files)
          -> near-duplicate removal -> top-k with a confidence verdict

Every stage can be switched off, which is how the ablation benchmark is run, and every result carries the rank it
had at each stage, which is what the technical view displays.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sqlalchemy import text

from schemesetu.db.models import KBChunk, KBSource
from schemesetu.knowledge.expansion import QueryPlan, analyse
from schemesetu.knowledge.index import KnowledgeBase, embedding_text, source_dict
from schemesetu.knowledge.rerank import BM25, LexicalReranker, Reranker, get_cross_encoder, tokenize

RRF_K = 60
RELIABILITY_WEIGHT = {"official": 1.0, "summary": 0.96, "unverified": 0.75}
SCHEME_BOOST = 1.6


@dataclass
class RetrievalConfig:
    dense: bool = True
    sparse: bool = True
    expand: bool = True
    rerank: bool = True
    dedupe: bool = True
    candidates: int = 30
    rerank_depth: int = 16
    k: int = 6


@dataclass
class Filters:
    scheme_id: str | None = None
    state: str | None = None  # keep central sources plus this state's
    level: str | None = None
    language: str | None = None
    role: str | None = None
    include_outdated: bool = False
    include_drafts: bool = False


@dataclass
class Hit:
    chunk_id: int
    scheme_id: str | None
    section: str
    heading: str
    role: str
    kind: str
    page: int | None
    text: str
    score: float
    ranks: dict[str, float]
    source: dict[str, Any]


@dataclass
class RetrievalResult:
    hits: list[Hit]
    plan: QueryPlan
    supported: bool  # is any evidence strong enough to answer from?
    engine: dict[str, str]
    threshold: float = 0.0  # score a passage must reach to count as evidence
    timings_ms: dict[str, float] = field(default_factory=dict)


@dataclass
class _Snapshot:
    revision: int
    chunks: dict[int, KBChunk]
    sources: dict[int, KBSource]
    bm25: BM25
    vector_ids: np.ndarray | None
    matrix: np.ndarray | None


class HybridRetriever:
    def __init__(self, kb: KnowledgeBase, reranker: str = "lexical", model_dir: str = "./models") -> None:
        self.kb = kb
        self.reranker_kind = reranker
        self.model_dir = model_dir
        self.aliases: dict[str, list[str]] = {}
        self._snap: _Snapshot | None = None
        self._lock = threading.Lock()

    def snapshot(self) -> _Snapshot:
        with self._lock:
            if self._snap is None or self._snap.revision != self.kb.revision:
                revision = self.kb.revision
                chunks, sources = self.kb.load()
                ids = matrix = None
                if not self.kb.postgres and (loaded := self.kb.vectors()):
                    ids, matrix = np.array(loaded[0]), loaded[1]
                bm25 = BM25({i: embedding_text(c.context, c.text) for i, c in chunks.items()})
                self._snap = _Snapshot(revision, chunks, sources, bm25, ids, matrix)
            return self._snap

    def reranker(self, snap: _Snapshot) -> Reranker:
        if self.reranker_kind == "bge-reranker-v2-m3":
            return get_cross_encoder(str(self.model_dir))
        return LexicalReranker(snap.bm25.idf)

    def _allowed(self, snap: _Snapshot, f: Filters) -> set[int]:
        statuses = {"current"} | ({"outdated"} if f.include_outdated else set())
        statuses |= {"draft"} if f.include_drafts else set()
        ok = {
            i
            for i, src in snap.sources.items()
            if src.status in statuses
            and (f.scheme_id is None or src.scheme_id == f.scheme_id)
            and (f.level is None or src.level == f.level)
            and (f.language is None or src.language == f.language)
            and (f.state is None or src.level == "central" or src.state == f.state)
        }
        return {i for i, c in snap.chunks.items() if c.source_id in ok and (f.role is None or c.role == f.role)}

    # ---- candidate generators ------------------------------------------------------------------------
    def _dense(self, snap: _Snapshot, plan: QueryPlan, allowed: set[int], n: int) -> list[int]:
        index = self.kb.active_index()
        embedder = self.kb.embedder
        if index is None or index.model != embedder.name:
            return []  # an index for the configured model is still being built; sparse search carries on
        # LSA only knows English vocabulary, so it sees the glossary translation; bge-m3 reads the question itself
        query = plan.text if embedder.dim >= 384 else plan.english or plan.text
        vector = embedder.embed([query])[0]
        if not np.any(vector):
            return []
        if self.kb.postgres:
            dim = int(index.dim)
            sql = text(
                f"SELECT chunk_id FROM chunk_embeddings WHERE index_id = {int(index.id)} "
                "AND chunk_id = ANY(:ids) "
                f"ORDER BY embedding::vector({dim}) <=> CAST(:q AS vector({dim})) LIMIT :n"
            )
            with self.kb.Session() as s:
                rows = s.execute(sql, {"ids": list(allowed), "q": json.dumps([float(x) for x in vector]), "n": n})
                return [r[0] for r in rows]
        if snap.matrix is None:
            return []
        mask = np.isin(snap.vector_ids, np.fromiter(allowed, dtype=int, count=len(allowed)))
        scores = np.where(mask, snap.matrix @ vector.astype(np.float32), -np.inf)
        order = np.argsort(-scores, kind="stable")[:n]
        return [int(snap.vector_ids[i]) for i in order if np.isfinite(scores[i])]

    def _sparse(self, snap: _Snapshot, plan: QueryPlan, allowed: set[int], n: int, expand: bool) -> list[int]:
        terms = plan.terms if expand else {t: 1.0 for t in tokenize(plan.text)}
        if not terms:
            return []
        if self.kb.postgres:
            # quoted lexemes with a prefix match; terms come from tokenize(), so no tsquery operator survives
            query = " | ".join(f"'{t}':*" if len(t) >= 4 else f"'{t}'" for t in terms)
            sql = text(
                "SELECT id FROM kb_chunks, to_tsquery('simple', :q) q "
                "WHERE to_tsvector('simple'::regconfig, context || ' ' || text) @@ q AND id = ANY(:ids) "
                "ORDER BY ts_rank_cd(to_tsvector('simple'::regconfig, context || ' ' || text), q, 1) DESC, id LIMIT :n"
            )
            with self.kb.Session() as s:
                return [r[0] for r in s.execute(sql, {"q": query, "ids": list(allowed), "n": n})]
        return [i for i, _ in snap.bm25.search(terms, allowed, n)]

    # ---- pipeline ------------------------------------------------------------------------------------
    def search(
        self, query: str, filters: Filters | None = None, config: RetrievalConfig | None = None
    ) -> RetrievalResult:
        filters, cfg = filters or Filters(), config or RetrievalConfig()
        timings: dict[str, float] = {}
        t0 = clock = time.perf_counter()

        def lap(stage: str) -> None:
            nonlocal clock
            now = time.perf_counter()
            timings[stage] = round((now - clock) * 1000, 2)
            clock = now

        snap = self.snapshot()
        plan = analyse(query, self.aliases, cfg.expand)
        allowed = self._allowed(snap, filters)
        lap("analyse")
        dense = self._dense(snap, plan, allowed, cfg.candidates) if cfg.dense and allowed else []
        lap("dense")
        sparse = self._sparse(snap, plan, allowed, cfg.candidates, cfg.expand) if cfg.sparse and allowed else []
        lap("sparse")

        fused: dict[int, float] = {}
        ranks: dict[int, dict[str, float]] = {}
        for name, ranking in (("dense", dense), ("sparse", sparse)):
            for rank, cid in enumerate(ranking, start=1):
                fused[cid] = fused.get(cid, 0.0) + 1 / (RRF_K + rank)
                ranks.setdefault(cid, {})[name] = rank
        for cid in fused:
            chunk = snap.chunks[cid]
            fused[cid] *= RELIABILITY_WEIGHT[snap.sources[chunk.source_id].reliability]
            if chunk.scheme_id in plan.scheme_ids:
                fused[cid] *= SCHEME_BOOST  # the question names this scheme
        order = sorted(fused, key=lambda c: (-fused[c], c))
        for rank, cid in enumerate(order, start=1):
            ranks[cid]["fused"] = rank
        lap("fuse")

        reranker = self.reranker(snap)
        scores: dict[int, float] = {}
        if cfg.rerank and order:
            head = order[: cfg.rerank_depth]
            cross = self.reranker_kind != "lexical"
            question = plan.text if cross or not plan.english else plan.english
            passages = [embedding_text(snap.chunks[c].context, snap.chunks[c].text) for c in head]
            for cid, score in zip(head, reranker.score(question, passages), strict=True):
                if chunk_scheme_named(snap.chunks[cid], plan):
                    score = score + (1 - score) * 0.25
                scores[cid] = score
            # the fused score breaks ties, which matters for the coarse lexical scorer
            order = sorted(head, key=lambda c: (-(scores[c] + fused[c]), c)) + order[cfg.rerank_depth :]
            for rank, cid in enumerate(order, start=1):
                ranks[cid]["reranked"] = rank
        lap("rerank")

        picked: list[int] = []
        shingles: list[set[str]] = []
        for cid in order:
            tokens = set(tokenize(snap.chunks[cid].text))
            if cfg.dedupe and any(len(tokens & s) / max(1, len(tokens | s)) >= 0.9 for s in shingles):
                continue
            picked.append(cid)
            shingles.append(tokens)
            if len(picked) >= cfg.k:
                break
        lap("dedupe")
        timings["total"] = round((time.perf_counter() - t0) * 1000, 2)

        hits = []
        for cid in picked:
            c = snap.chunks[cid]
            hits.append(
                Hit(
                    chunk_id=cid,
                    scheme_id=c.scheme_id,
                    section=c.section,
                    heading=c.heading,
                    role=c.role,
                    kind=c.kind,
                    page=c.page,
                    text=c.text,
                    score=round(scores.get(cid, fused[cid]), 4),
                    ranks=ranks[cid],
                    source=source_dict(snap.sources[c.source_id]),
                )
            )
        threshold = reranker.threshold if cfg.rerank else 0.0
        supported = bool(hits) and max(h.score for h in hits) >= threshold
        engine = {
            "embedder": self.kb.embedder.name if dense else "none",
            "sparse": "postgres-fts" if self.kb.postgres else "bm25",
            "reranker": reranker.name if cfg.rerank else "none",
        }
        return RetrievalResult(hits, plan, supported, engine, threshold, timings)


def chunk_scheme_named(chunk: KBChunk, plan: QueryPlan) -> bool:
    return chunk.scheme_id is not None and chunk.scheme_id in plan.scheme_ids
