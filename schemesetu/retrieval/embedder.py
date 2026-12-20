"""Text embedders.

Default: LSA (TF-IDF over word 1-2 grams and character 3-5 grams, reduced with
truncated SVD and L2-normalised). It needs no GPU or model download, is deterministic,
and its dense vectors are stored in pgvector exactly like neural embeddings would be.
Set SCHEMESETU_EMBEDDER=st:<model-name> to use a sentence-transformers model instead.
"""

from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion

from schemesetu.corpus import chunk_guideline, load_all_guidelines

EMBED_DIM = 128


class LSAEmbedder:
    name = "lsa"

    def __init__(self, corpus: list[str], dim: int = EMBED_DIM, seed: int = 0) -> None:
        self.vectorizer = FeatureUnion(
            [
                ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, stop_words="english")),
                ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)),
            ]
        )
        X = self.vectorizer.fit_transform(corpus)
        n_comp = min(dim, X.shape[0] - 1, X.shape[1] - 1)
        self.svd = TruncatedSVD(n_components=n_comp, random_state=seed).fit(X)
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        Z = self.svd.transform(self.vectorizer.transform(texts))
        if Z.shape[1] < self.dim:
            Z = np.pad(Z, ((0, 0), (0, self.dim - Z.shape[1])))
        norms = np.linalg.norm(Z, axis=1, keepdims=True)
        return Z / np.where(norms == 0, 1, norms)


class SentenceTransformerEmbedder:  # pragma: no cover - optional dependency
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.dim = self.model.get_sentence_embedding_dimension()
        self.name = f"st:{model_name}"

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True))


def corpus_texts() -> list[str]:
    texts = []
    for corpus in ("dev",):
        for doc in load_all_guidelines(corpus).values():
            texts.extend(c.text for c in chunk_guideline(doc))
    return texts


@lru_cache(maxsize=1)
def get_embedder():
    spec = os.environ.get("SCHEMESETU_EMBEDDER", "lsa")
    if spec.startswith("st:"):
        return SentenceTransformerEmbedder(spec[3:])
    return LSAEmbedder(corpus_texts())
