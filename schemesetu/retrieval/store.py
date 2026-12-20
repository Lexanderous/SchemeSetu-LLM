"""In-memory vector store (the Postgres/pgvector store lives in schemesetu.db)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from schemesetu.corpus import Chunk


@dataclass
class SearchHit:
    chunk_id: str
    scheme_id: str
    section: str
    heading: str
    text: str
    score: float


class InMemoryVectorStore:
    def __init__(self, embedder) -> None:
        self.embedder = embedder
        self.chunks: list[Chunk] = []
        self.matrix: np.ndarray | None = None

    def add(self, chunks: list[Chunk]) -> None:
        self.chunks.extend(chunks)
        vecs = self.embedder.embed([c.text for c in chunks])
        self.matrix = vecs if self.matrix is None else np.vstack([self.matrix, vecs])

    def search(self, query: str, k: int = 5, scheme_id: str | None = None) -> list[SearchHit]:
        if self.matrix is None:
            return []
        q = self.embedder.embed([query])[0]
        scores = self.matrix @ q
        order = np.argsort(-scores)
        hits: list[SearchHit] = []
        for i in order:
            c = self.chunks[int(i)]
            if scheme_id and c.scheme_id != scheme_id:
                continue
            hits.append(SearchHit(c.chunk_id, c.scheme_id, c.section, c.heading, c.text, float(scores[i])))
            if len(hits) >= k:
                break
        return hits
