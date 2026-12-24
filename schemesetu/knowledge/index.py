"""Knowledge base: versioned sources, chunks and embedding indexes.

Sources are versioned by a stable key. Re-ingesting identical content is a no-op; changed content becomes a new
version and the previous one is kept, marked outdated, so an old answer can always be traced to what it cited.

Embeddings live in numbered indexes, one per model. A rebuild fills a new index in the background and swaps it in
atomically; searches keep using the old one until then.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import sessionmaker

from schemesetu.db.models import ChunkEmbedding, EmbeddingIndex, KBChunk, KBSource
from schemesetu.knowledge.chunking import ChunkDraft
from schemesetu.retrieval.embedder import get_embedder

log = logging.getLogger(__name__)
RELIABILITY = ("official", "summary", "unverified")


def embedding_text(context: str, body: str) -> str:
    return f"{context}. {body}" if context else body


class KnowledgeBase:
    def __init__(self, session: sessionmaker, dialect: str, embedder_spec: str = "lsa") -> None:
        self.Session = session
        self.postgres = dialect == "postgresql"
        self.spec = embedder_spec
        self.revision = 0  # bumped on every change so in-memory caches know when to refresh
        self._lock = threading.RLock()

    @property
    def embedder(self) -> Any:
        return get_embedder(self.spec)

    # ---- sources -------------------------------------------------------------------------------------
    def add_source(self, meta: dict[str, Any], drafts: list[ChunkDraft], embed: bool = True) -> tuple[KBSource, bool]:
        """Store a source version. Returns (source, created)."""
        if meta.get("reliability", "summary") not in RELIABILITY:
            raise ValueError(f"reliability must be one of {RELIABILITY}")
        digest = hashlib.sha256("\n".join(f"{d.section}|{d.text}" for d in drafts).encode()).hexdigest()
        with self._lock, self.Session.begin() as s:
            latest = s.scalar(
                select(KBSource).where(KBSource.key == meta["key"]).order_by(KBSource.version.desc()).limit(1)
            )
            if latest is not None and latest.content_hash == digest and latest.status != "outdated":
                if meta.get("last_verified_on"):
                    latest.last_verified_on = meta["last_verified_on"]
                return latest, False
            status = meta.get("status", "current")
            source = KBSource(
                **{k: v for k, v in meta.items() if k != "status"},
                status=status,
                version=latest.version + 1 if latest else 1,
                content_hash=digest,
            )
            s.add(source)
            s.flush()
            chunks = [
                KBChunk(
                    source_id=source.id,
                    scheme_id=source.scheme_id,
                    ordinal=i,
                    section=d.section[:32],
                    heading=d.heading[:300],
                    role=d.role,
                    kind=d.kind,
                    page=d.page,
                    text=d.text,
                    context=d.context,
                    text_hash=d.text_hash,
                )
                for i, d in enumerate(drafts)
            ]
            s.add_all(chunks)
            s.flush()
            if status == "current":
                self._retire_older(s, source)
            index = self._active(s)
            if embed and index is not None and index.model == self.embedder.name:
                vectors = self.embedder.embed([embedding_text(c.context, c.text) for c in chunks])
                s.add_all(
                    ChunkEmbedding(index_id=index.id, chunk_id=c.id, embedding=v.tolist())
                    for c, v in zip(chunks, vectors, strict=True)
                )
                index.chunk_count += len(chunks)
            self.revision += 1
            return source, True

    @staticmethod
    def _retire_older(s: Any, source: KBSource) -> None:
        s.execute(
            update(KBSource)
            .where(KBSource.key == source.key, KBSource.id != source.id, KBSource.status == "current")
            .values(status="outdated")
        )

    def set_status(self, source_id: int, status: str, reliability: str | None = None) -> KBSource:
        if status not in ("current", "outdated", "draft"):
            raise ValueError("status must be current, outdated or draft")
        if reliability is not None and reliability not in RELIABILITY:
            raise ValueError(f"reliability must be one of {RELIABILITY}")
        with self._lock, self.Session.begin() as s:
            source = s.get(KBSource, source_id)
            if source is None:
                raise KeyError(source_id)
            source.status = status
            if reliability:
                source.reliability = reliability
            if status == "current":
                self._retire_older(s, source)
                source.last_verified_on = date.today()
            self.revision += 1
            return source

    def delete_source(self, source_id: int) -> None:
        with self._lock, self.Session.begin() as s:
            if s.execute(delete(KBSource).where(KBSource.id == source_id)).rowcount == 0:
                raise KeyError(source_id)
            self.revision += 1

    def sources(self, scheme_id: str | None = None) -> list[dict[str, Any]]:
        with self.Session() as s:
            q = select(KBSource, func.count(KBChunk.id)).outerjoin(KBChunk, KBChunk.source_id == KBSource.id)
            q = q.group_by(KBSource.id).order_by(KBSource.id.desc())
            if scheme_id:
                q = q.where(KBSource.scheme_id == scheme_id)
            return [{**source_dict(src), "chunks": n} for src, n in s.execute(q)]

    # ---- embedding indexes ---------------------------------------------------------------------------
    @staticmethod
    def _active(s: Any) -> EmbeddingIndex | None:
        return s.scalar(select(EmbeddingIndex).where(EmbeddingIndex.status == "active"))

    def active_index(self) -> EmbeddingIndex | None:
        with self.Session() as s:
            return self._active(s)

    def indexes(self) -> list[dict[str, Any]]:
        with self.Session() as s:
            return [
                {
                    "id": i.id,
                    "model": i.model,
                    "dim": i.dim,
                    "status": i.status,
                    "chunks": i.chunk_count,
                    "created_at": i.created_at,
                    "activated_at": i.activated_at,
                }
                for i in s.scalars(select(EmbeddingIndex).order_by(EmbeddingIndex.id.desc()))
            ]

    def needs_reindex(self) -> bool:
        index = self.active_index()
        return index is None or index.model != self.embedder.name

    def reindex(self) -> dict[str, Any]:
        """Embed every chunk into a new index, then make it the active one in a single transaction."""
        embedder = self.embedder
        with self.Session.begin() as s:
            index = EmbeddingIndex(model=embedder.name, dim=embedder.dim)
            s.add(index)
            s.flush()
            index_id = index.id
        try:
            done = 0
            while True:
                with self.Session.begin() as s:
                    have = select(ChunkEmbedding.chunk_id).where(ChunkEmbedding.index_id == index_id)
                    rows = s.execute(
                        select(KBChunk.id, KBChunk.context, KBChunk.text)
                        .where(KBChunk.id.not_in(have))
                        .order_by(KBChunk.id)
                        .limit(128)
                    ).all()
                    if not rows:
                        break
                    vectors = embedder.embed([embedding_text(r.context, r.text) for r in rows])
                    s.add_all(
                        ChunkEmbedding(index_id=index_id, chunk_id=r.id, embedding=v.tolist())
                        for r, v in zip(rows, vectors, strict=True)
                    )
                    done += len(rows)
            if self.postgres:
                # one partial index per model, because pgvector needs a fixed dimension to build HNSW
                with self.Session.begin() as s:
                    s.execute(
                        text(
                            f"CREATE INDEX IF NOT EXISTS ix_hnsw_{int(index_id)} ON chunk_embeddings "
                            f"USING hnsw ((embedding::vector({int(embedder.dim)})) vector_cosine_ops) "
                            f"WHERE index_id = {int(index_id)}"
                        )
                    )
            with self._lock, self.Session.begin() as s:
                old = [i.id for i in s.scalars(select(EmbeddingIndex).where(EmbeddingIndex.status == "active"))]
                s.execute(update(EmbeddingIndex).where(EmbeddingIndex.id.in_(old)).values(status="retired"))
                s.execute(
                    update(EmbeddingIndex)
                    .where(EmbeddingIndex.id == index_id)
                    .values(status="active", activated_at=datetime.now(UTC), chunk_count=done)
                )
                self.revision += 1
            self._drop_vectors(old)
        except Exception:
            with self.Session.begin() as s:
                s.execute(update(EmbeddingIndex).where(EmbeddingIndex.id == index_id).values(status="failed"))
            self._drop_vectors([index_id])
            raise
        log.info("embedding index %d active: %s, %d chunks", index_id, embedder.name, done)
        return {"index_id": index_id, "model": embedder.name, "chunks": done}

    def _drop_vectors(self, index_ids: list[int]) -> None:
        with self.Session.begin() as s:
            for i in index_ids:
                s.execute(delete(ChunkEmbedding).where(ChunkEmbedding.index_id == i))
                if self.postgres:
                    s.execute(text(f"DROP INDEX IF EXISTS ix_hnsw_{int(i)}"))

    # ---- access for retrieval ------------------------------------------------------------------------
    def load(self) -> tuple[dict[int, KBChunk], dict[int, KBSource]]:
        with self.Session() as s:
            sources = {x.id: x for x in s.scalars(select(KBSource))}
            chunks = {x.id: x for x in s.scalars(select(KBChunk))}
            return chunks, sources

    def vectors(self) -> tuple[list[int], np.ndarray] | None:
        with self.Session() as s:
            index = self._active(s)
            if index is None or index.model != self.embedder.name:
                return None
            rows = s.execute(
                select(ChunkEmbedding.chunk_id, ChunkEmbedding.embedding).where(ChunkEmbedding.index_id == index.id)
            ).all()
        if not rows:
            return None
        return [r[0] for r in rows], np.array([r[1] for r in rows], dtype=np.float32)


def source_dict(src: KBSource) -> dict[str, Any]:
    keys = (
        "id key version scheme_id title source_type publisher url level state language reliability status "
        "published_on last_verified_on file_name parser pages created_at"
    ).split()
    return {k: getattr(src, k) for k in keys}
