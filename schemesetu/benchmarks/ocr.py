"""Reading certificates: character and word errors, and how many fields a person would have to correct."""

from __future__ import annotations

import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from schemesetu.benchmarks.common import DATA, load, mean, percentile, report, table
from schemesetu.documents.extract import extract
from schemesetu.documents.ocr import get_ocr

LANGUAGES = {"en": "English", "hi": "Hindi", "bn": "Bengali"}


def distance(a: list[str] | str, b: list[str] | str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, start=1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def clean(text: str) -> str:
    # NFKC so that two encodings of the same Bengali or Hindi letter are not counted as a mistake
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def error_rates(reference: str, read: str) -> tuple[float, float]:
    ref, got = clean(reference), clean(read)
    return distance(ref, got) / len(ref), distance(ref.split(), got.split()) / len(ref.split())


def same(expected: Any, value: Any) -> bool:
    if isinstance(expected, str) and isinstance(value, str):
        return clean(expected).lower() == clean(value).lower()
    return expected == value


def read_one(ocr: Any, label: dict[str, Any], condition: str) -> dict[str, Any]:
    path = DATA / "ocr" / f"{label['id']}-{condition}.{'png' if condition == 'scan' else 'jpg'}"
    t0 = time.perf_counter()
    result = ocr.read_bytes(path.read_bytes())
    seconds = time.perf_counter() - t0
    extraction = extract(result)
    found = {f.field: f for f in extraction.fields}
    cer, wer = error_rates(label["text"], result.text)
    outcomes = {
        name: "right" if name in found and same(value, found[name].value) else "wrong" if name in found else "missing"
        for name, value in label["fields"].items()
    }
    return {
        "language": label["language"],
        "condition": condition,
        "cer": cer,
        "wer": wer,
        "seconds": seconds,
        "type_ok": extraction.doc_type == label["doc_type"],
        "outcomes": outcomes,
        "wrong_confidence": [found[n].confidence for n, o in outcomes.items() if o == "wrong"],
        "id": label["id"],
    }


def row(name: str, docs: list[dict[str, Any]]) -> list[Any]:
    outcomes = [o for d in docs for o in d["outcomes"].values()]
    return [
        name,
        len(docs),
        mean([d["cer"] for d in docs]),
        mean([d["wer"] for d in docs]),
        f"{sum(d['type_ok'] for d in docs)} of {len(docs)}",
        outcomes.count("right") / len(outcomes),
        outcomes.count("wrong") / len(outcomes),
        outcomes.count("missing") / len(outcomes),
        1 - outcomes.count("right") / len(outcomes),
    ]


def run() -> dict[str, Any]:
    ocr = get_ocr("eng+hin+ben")
    if ocr is None:
        raise RuntimeError("Tesseract is not installed")
    labels = load("ocr/labels.json")
    jobs = [(label, condition) for label in labels for condition in ("scan", "photo")]
    with ThreadPoolExecutor(2) as pool:
        docs = list(pool.map(lambda j: read_one(ocr, *j), jobs))
    rows = []
    for condition, title in (("scan", "clean scan"), ("photo", "phone photo")):
        for code, language in LANGUAGES.items():
            chosen = [d for d in docs if d["condition"] == condition and d["language"] == code]
            rows.append(row(f"{language}, {title}", chosen))
        rows.append(row(f"All, {title}", [d for d in docs if d["condition"] == condition]))
    names = sorted({n for d in docs for n in d["outcomes"]})
    fields = []
    for n in names:
        seen = [d["outcomes"][n] for d in docs if n in d["outcomes"]]
        fields.append([n.replace("_", " "), len(seen), seen.count("right"), seen.count("wrong"), seen.count("missing")])
    return report(
        "Document reading",
        f"{len(labels)} invented certificates in English, Hindi and Bengali, each as a clean scan and as a simulated phone "
        f"photo (benchmarks/ocr, made by scripts/build_ocr_dataset.py). Read with {ocr.name}.",
        [
            table(
                "Text and fields",
                [
                    "Documents",
                    "Files",
                    "CER",
                    "WER",
                    "Type recognised",
                    "Fields right",
                    "Fields wrong",
                    "Fields missing",
                    "Correction rate",
                ],
                rows,
                "CER and WER are the share of characters and words read wrongly, lower is better. The correction rate is the "
                "share of fields a person has to fix or fill in on the confirmation screen.",
            ),
            table("By field", ["Field", "Labelled", "Right", "Wrong", "Missing"], fields),
            table(
                "Time per page",
                ["Median seconds", "95th percentile seconds"],
                [[percentile([d["seconds"] for d in docs], 0.5), percentile([d["seconds"] for d in docs], 0.95)]],
            ),
        ],
        [
            "The certificates are rendered from digital fonts. Real ones have stamps, handwriting, creases and seals, so "
            "real results will be worse.",
            "Tamil and Telugu text can be read, but the field labels are only matched in English, Hindi and Bengali.",
            "Ten documents is a small sample.",
        ],
    )
