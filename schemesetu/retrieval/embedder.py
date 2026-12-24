"""Text embedders behind one small interface: `name`, `dim`, `embed(texts) -> unit vectors`.

* lsa (default): TF-IDF over word 1-2 grams and character 3-5 grams, reduced with truncated SVD. It needs no
  download, is deterministic, and is the only option small enough for the browser demo.
* bge-m3: BAAI/bge-m3 (1024 dimensions, 100+ languages) as int8 ONNX. Runs on a CPU without PyTorch.
* st:<name>: any sentence-transformers model.

`name` identifies the exact model, so a stored vector is never compared with one from a different model.
"""

from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path

import numpy as np

from schemesetu.corpus import CORPORA, chunk_guideline, load_all_guidelines

EMBED_DIM = 128


class LSAEmbedder:
    def __init__(self, corpus: list[str], dim: int = EMBED_DIM, seed: int = 0) -> None:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.pipeline import FeatureUnion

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
        self.name = "lsa-" + hashlib.sha256("\n".join(corpus).encode()).hexdigest()[:8]

    def embed(self, texts: list[str]) -> np.ndarray:
        Z = self.svd.transform(self.vectorizer.transform(texts))
        if Z.shape[1] < self.dim:
            Z = np.pad(Z, ((0, 0), (0, self.dim - Z.shape[1])))
        norms = np.linalg.norm(Z, axis=1, keepdims=True)
        return Z / np.where(norms == 0, 1, norms)


class OnnxModel:  # pragma: no cover - needs model files
    """Tokenizer plus ONNX session with XLM-RoBERTa padding, shared by the embedder and the reranker."""

    PAD = 1

    def __init__(self, directory: Path, model_file: str, max_tokens: int) -> None:
        if not (directory / model_file).exists():
            raise RuntimeError(f"{directory / model_file} is missing; run `schemesetu models pull`")
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = int(os.environ.get("SCHEMESETU_MODEL_THREADS") or min(4, os.cpu_count() or 1))
        self.session = ort.InferenceSession(str(directory / model_file), options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.max_tokens = max_tokens

    def run(self, inputs: list) -> list[np.ndarray]:
        encoded = [e.ids for e in self.tokenizer.encode_batch(inputs)]
        ids = [e if len(e) <= self.max_tokens else e[: self.max_tokens - 1] + e[-1:] for e in encoded]
        width = max(len(e) for e in ids)
        input_ids = np.array([e + [self.PAD] * (width - len(e)) for e in ids], dtype=np.int64)
        mask = np.array([[1] * len(e) + [0] * (width - len(e)) for e in ids], dtype=np.int64)
        return self.session.run(None, {"input_ids": input_ids, "attention_mask": mask})


class BGEM3Embedder:  # pragma: no cover - needs model files
    name = "bge-m3-int8"
    dim = 1024

    def __init__(self, model_dir: Path) -> None:
        self.model = OnnxModel(model_dir / "bge-m3", "sentence_transformers_int8.onnx", 512)

    def embed(self, texts: list[str]) -> np.ndarray:
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # similar lengths waste less padding
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for start in range(0, len(order), 16):
            batch = order[start : start + 16]
            vectors = self.model.run([texts[i] for i in batch])[-1]
            out[batch] = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
        return out


class SentenceTransformerEmbedder:  # pragma: no cover - optional dependency
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.dim = self.model.get_sentence_embedding_dimension()
        self.name = f"st:{model_name}"

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True))


def corpus_texts(corpora: tuple[str, ...] | None = None) -> list[str]:
    """Texts LSA is fitted on: every catalogue corpus, never the held-out benchmark wording."""
    names = corpora or tuple(c for c in CORPORA if c != "heldout")
    return [c.text for name in names for doc in load_all_guidelines(name).values() for c in chunk_guideline(doc)]


@lru_cache(maxsize=4)
def get_embedder(spec: str | None = None):
    spec = spec or os.environ.get("SCHEMESETU_EMBEDDER") or "lsa"
    if spec.startswith("st:"):
        return SentenceTransformerEmbedder(spec[3:])
    if spec == "bge-m3":
        return BGEM3Embedder(Path(os.environ.get("SCHEMESETU_MODEL_DIR") or "./models"))
    if spec == "lsa":
        return LSAEmbedder(corpus_texts())
    raise ValueError(f"unknown embedder {spec!r}; use lsa, bge-m3 or st:<model>")
