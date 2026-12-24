"""Download of the optional model files, pinned by SHA-256."""

from __future__ import annotations

import hashlib
from pathlib import Path

FILES = {
    "bge-m3": {
        "tokenizer.json": (
            "Xenova/bge-m3",
            "tokenizer.json",
            "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
        ),
        "sentence_transformers_int8.onnx": (
            "Xenova/bge-m3",
            "onnx/sentence_transformers_int8.onnx",
            "e5b42096865cef734247dd8c7a44e35d305b70ba0c3736758065e1cad50f6453",
        ),
    },
    "bge-reranker-v2-m3": {
        "tokenizer.json": (
            "onnx-community/bge-reranker-v2-m3-ONNX",
            "tokenizer.json",
            "8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3",
        ),
        "model_int8.onnx": (
            "onnx-community/bge-reranker-v2-m3-ONNX",
            "onnx/model_int8.onnx",
            "912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d",
        ),
    },
}


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def pull(model_dir: Path, names: list[str] | None = None) -> None:  # pragma: no cover - network
    import httpx

    for name in names or list(FILES):
        for file, (repo, remote, sha) in FILES[name].items():
            target = model_dir / name / file
            if target.exists() and _digest(target) == sha:
                print(f"ok        {target}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(target.suffix + ".part")
            print(f"download  {target}")
            url = f"https://huggingface.co/{repo}/resolve/main/{remote}"
            with httpx.stream("GET", url, follow_redirects=True, timeout=120) as resp, partial.open("wb") as fh:
                resp.raise_for_status()
                for block in resp.iter_bytes(1 << 20):
                    fh.write(block)
            if _digest(partial) != sha:
                partial.unlink()
                raise SystemExit(f"{file}: checksum mismatch, refusing to use the download")
            partial.rename(target)
