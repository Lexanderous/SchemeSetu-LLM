"""Are the assistant's answers right, cited and free of invented figures?

Answers that quote passages are produced on the spot. Answers written by a language model take a minute each on a CPU,
so they are recorded once with `record` and scored from the file, which also lets anyone read them.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from schemesetu.assistant.guard import _sentences, verify_answer
from schemesetu.benchmarks.common import DATA, load, mean, percentile, report, service, table, wilson

RECORDED = "qwen_answers.jsonl"
HEADER = [
    "Answer method", "Questions", "Correct", "95% interval", "Cites a right clause", "Citation precision",
    "Sentences with an unsupported figure", "Median ms",
]  # fmt: skip
_DIGITS = {ord(c): str(i % 10) for i, c in enumerate("०१२३४५६७८९০১২৩৪৫৬৭৮৯௦௧௨௩௪௫௬௭௮௯౦౧౨౩౪౫౬౭౮౯")}
_LAKH = re.compile("लाख|লক্ষ|লাখ|லட்சம்|லட்ச|లక్షల|లక్ష")
# Facts that can be checked in any language: a figure, or a name that stays in Latin script
_NUMERIC = re.compile(r"^[\d.,]+( lakh)?$")


def plain(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d)", "", _LAKH.sub(" lakh", text.translate(_DIGITS))).lower().replace("  ", " ")


def contains(answer: str, fact: str) -> bool:
    fact, answer = plain(fact), plain(answer)
    if _NUMERIC.match(fact):
        number = re.sub(r"(\.\d*?)0+(?= |$)", r"\1", fact).rstrip(".")  # 1.20 lakh and 1.2 lakh are the same
        variants = {fact, number}
        if m := re.fullmatch(r"([\d.]+) lakh", number):
            variants.add(str(round(float(m.group(1)) * 100_000)))
        return any(re.search(rf"(?<![\d.]){re.escape(v)}(?!\d|\.\d)", answer) for v in variants)
    return fact in answer


def prepare(out: Path, embedder: str, reranker: str, limit: int) -> None:  # pragma: no cover - needs model files
    """Retrieve the evidence for a sample of the questions and save the prompts.

    Kept apart from `record` so that the embedding models and the language model never share memory.
    """
    entries = []
    with service(embedder, reranker) as svc:
        for q in sample(load("questions.json"), limit):
            turn = svc.assistant.prepare(q["question"], [], None, None)
            if not turn.result.supported:
                continue
            hits = enumerate(turn.result.hits, start=1)
            entries.append(
                {
                    "id": q["id"],
                    "rewritten": turn.rewritten,
                    "retrieval": f"{embedder} + {reranker}",
                    "passages": [
                        {"n": i, "scheme_id": h.scheme_id, "section": h.section, "text": f"{h.heading} {h.text}"}
                        for i, h in hits
                    ],
                    "messages": svc.assistant._messages(turn, [], None, turn.result.plan.language),
                }
            )
    out.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")


def record(prompts: Path, model: str, base_url: str) -> None:  # pragma: no cover - needs a model
    """Send the prepared prompts to a real model and keep everything it wrote, before any check."""
    from schemesetu.llm import OpenAICompatibleBackend

    path = DATA / RECORDED
    done = {r["id"] for r in load(RECORDED)} if path.exists() else set()
    backend = OpenAICompatibleBackend(model, base_url, timeout=1800, guided_json=False, max_retries=1)
    for entry in json.loads(prompts.read_text(encoding="utf-8")):
        if entry["id"] in done:
            continue
        t0 = time.perf_counter()
        text = backend.generate(entry.pop("messages"), temperature=0.1, max_tokens=420).text
        entry.update(model=model, raw=text, seconds=round(time.perf_counter() - t0, 1))
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(entry["id"], entry["seconds"], "s", flush=True)


def sample(questions: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Every third English question, plus two per other language whose answer is a figure."""
    english = [q for q in questions if q["language"] == "en" and q["scheme_id"]][::3]
    others = []
    for lang in ("hi", "bn", "ta", "te"):
        numeric = [
            q for q in questions if q["language"] == lang and q["scheme_id"] and _NUMERIC.match(q["must_contain"])
        ]
        others += numeric[:2]
    return (english[: limit - len(others)] + others)[:limit]


def judge(q: dict[str, Any], text: str, passages: dict[int, dict[str, Any]], question: str) -> dict[str, Any]:
    check = verify_answer(text, {n: p["text"] for n, p in passages.items()}, question)
    sentences = _sentences(text)
    cited = [int(n) for n in dict.fromkeys(re.findall(r"\[(\d+)\]", text))]
    good = [
        n in passages and passages[n]["scheme_id"] == q["scheme_id"] and passages[n]["section"] in q["sections"]
        for n in cited
    ]
    return {
        "correct": contains(text, q["must_contain"]),
        "cites_right": any(good),
        "citation_precision": sum(good) / len(good) if good else 0.0,
        "unsupported": len(check.removed),
        "sentences": len(sentences),
        "correct_after_check": contains(check.text, q["must_contain"]),
    }


def summarise(name: str, judged: list[dict[str, Any]], seconds: list[float]) -> list[Any]:
    n = len(judged)
    correct = sum(j["correct_after_check"] for j in judged)
    return [
        name,
        n,
        correct / n,
        wilson(correct, n),
        sum(j["cites_right"] for j in judged) / n,
        mean([j["citation_precision"] for j in judged]),
        sum(j["unsupported"] for j in judged) / max(1, sum(j["sentences"] for j in judged)),
        percentile(seconds, 0.5),
    ]


def extractive(embedder: str, reranker: str, questions: list[dict[str, Any]]) -> dict[str, Any]:
    judged, seconds, ids, declined, off_topic, missed = [], [], [], 0, 0, 0
    with service(embedder, reranker) as svc:
        for q in questions:
            t0 = time.perf_counter()
            final = list(svc.assistant.reply(q["question"], []))[-1]
            took = (time.perf_counter() - t0) * 1000
            if q["scheme_id"] is None:
                off_topic += 1
                declined += not final["meta"]["supported"]
                continue
            seconds.append(took)
            ids.append(q["id"])
            missed += not final["meta"]["supported"]
            passages = {c["n"]: {**c, "text": f"{c['heading']} {c['text']}"} for c in final["meta"]["citations"]}
            judged.append(judge(q, final["content"], passages, q["question"]))
    return {
        "judged": judged, "ms": seconds, "ids": ids, "declined": declined, "off_topic": off_topic, "missed": missed,
    }  # fmt: skip


def run(model_dir: str = "") -> dict[str, Any]:
    questions = load("questions.json")
    by_id = {q["id"]: q for q in questions}
    rows, decline_rows = [], []
    stacks = [("Quoting, LSA search", "lsa", "lexical")]
    if model_dir and (Path(model_dir) / "bge-m3").exists():
        stacks.append(("Quoting, bge-m3 search", "bge-m3", "bge-reranker-v2-m3"))
    results = {}
    for name, embedder, reranker in stacks:
        e = results[name] = extractive(embedder, reranker, questions)
        rows.append(summarise(name, e["judged"], e["ms"]))
        decline_rows.append([name, f"{e['declined']} of {e['off_topic']}", f"{e['missed']} of {len(e['judged'])}"])
    tables = [
        table(
            "All answerable questions",
            HEADER,
            rows,
            "Correct means the answer contains the required fact. Citation precision is the share of cited clauses that "
            "are labelled as answering the question.",
        ),
        table("Declining to answer", ["Answer method", "Off-topic questions declined", "Answerable questions declined"], decline_rows),
    ]  # fmt: skip
    if (DATA / RECORDED).exists():
        recorded = load(RECORDED)
        generated = [
            judge(by_id[r["id"]], r["raw"], {p["n"]: p for p in r["passages"]}, r["rewritten"]) for r in recorded
        ]
        same = {r["id"] for r in recorded}
        model = recorded[0]["model"]
        compare = [summarise(f"Written by {model}", generated, [r["seconds"] * 1000 for r in recorded])]
        for name, e in results.items():
            pairs = [(j, ms) for i, j, ms in zip(e["ids"], e["judged"], e["ms"], strict=True) if i in same]
            compare.append(summarise(name, [p[0] for p in pairs], [p[1] for p in pairs]))
        removed = sum(j["unsupported"] for j in generated)
        tables.append(
            table(
                "Language model compared with quoting, on the same questions",
                HEADER,
                compare,
                f"The model's answers are kept in benchmarks/{RECORDED}. The answer check removed {removed} of "
                f"{sum(j['sentences'] for j in generated)} sentences it wrote. Its time is for 4-bit weights on a shared CPU; "
                "a GPU is far faster.",
            )
        )  # fmt: skip
    return report(
        "Assistant",
        f"The same questions as the retrieval benchmark. Each has one fact a correct answer must contain. "
        f"Language model answers cover a fixed sample of {len(load(RECORDED)) if (DATA / RECORDED).exists() else 0} questions.",
        tables,
        [
            "Checking for one required fact is stricter than it looks on lists and laxer than a human reader on wording. "
            "It does not judge tone or completeness.",
            "The unsupported-figure check is automatic: it catches invented numbers and citations, not a wrong paraphrase "
            "that uses only numbers from the source.",
            "That happened once in the recorded answers: asked how families are chosen for rural housing, the model used a "
            "clause of the health scheme, cited it correctly, and was wrong (question q31).",
            "Questions for which search found no support never reach the model, so they are missing from its sample "
            "(1 of the 22 drawn).",
        ],
    )
