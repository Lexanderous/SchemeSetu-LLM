"""The benchmarks are only worth something if their arithmetic and their labels are right."""

import re

import pytest

from schemesetu.benchmarks import compiler, eligibility, ocr, recommendation, retrieval
from schemesetu.benchmarks.assistant import contains
from schemesetu.benchmarks.common import DATA, load, markdown, wilson
from schemesetu.corpus import load_all_guidelines
from schemesetu.llm import extract_json


def test_ranking_scores_by_hand():
    s = retrieval.score([False, True, False, True, False], relevant=2)
    assert s["p1"] == 0 and s["p3"] == pytest.approx(1 / 3) and s["recall"] == 1 and s["mrr"] == 0.5
    assert s["ndcg"] == pytest.approx((1 / 1.58496 + 1 / 2.32193) / (1 + 1 / 1.58496), rel=1e-4)
    assert retrieval.score([], relevant=1)["ndcg"] == 0
    assert recommendation.rank_scores(["a", "b"], {"b"})["ndcg"] == pytest.approx(0.6309, rel=1e-3)
    assert wilson(5, 10) == "0.24 to 0.76"


def test_question_labels_point_at_clauses_that_hold_the_answer():
    docs = load_all_guidelines("catalog")
    for q in load("questions.json"):
        if q["scheme_id"] is None:
            continue
        clauses = {c.section: c.text for c in docs[q["scheme_id"]].clauses}
        assert set(q["sections"]) <= set(clauses), q["id"]
        assert contains(" ".join(clauses[s] for s in q["sections"]), q["must_contain"]), q["id"]


def test_required_fact_is_matched_across_scripts_and_formats():
    assert contains("यह ₹ 6,000 है", "6,000") and contains("৬,০০০ টাকা", "6,000")
    assert (
        contains("Rs 1.2 lakh", "1.20 lakh")
        and contains("Rs 1,20,000", "1.20 lakh")
        and contains("1.20 लाख", "1.20 lakh")
    )
    assert (
        not contains("Rs 16,000", "6,000") and not contains("Rs 6,000.50", "6,000") and not contains("140 days", "40")
    )


def test_engine_agrees_with_the_second_implementation():
    result = eligibility.run(n=120, seed=11)
    engine = [r for r in result["tables"][0]["rows"] if r[0].startswith("Rule engine")]
    assert all(r[2] == 1.0 for r in engine)
    assert result["tables"][1]["rows"][-1][1] == "none"


def test_eligibility_benchmark_can_fail(monkeypatch):
    """A wrong rule has to show up, otherwise perfect agreement means nothing."""
    monkeypatch.setitem(eligibility.ORACLE, "pmsby", lambda p: 18 <= p["age"] <= 69 and p["has_bank_account"])
    assert "pmsby" in eligibility.run(n=400, seed=11)["tables"][1]["rows"][-1][1]


def test_error_rates():
    assert ocr.distance("kitten", "sitting") == 3
    assert ocr.error_rates("a b c d", "a x c d") == (pytest.approx(1 / 7), 0.25)


def test_ocr_labels_have_their_files():
    for label in load("ocr/labels.json"):
        for suffix in ("scan.png", "photo.jpg"):
            assert (DATA / "ocr" / f"{label['id']}-{suffix}").exists()


def test_compiler_scores_come_from_the_recording():
    rows = {r[0]: r for r in compiler.run()["tables"][0]["rows"]}
    failed = sum(r["rules"] is None for r in load(compiler.RECORDED))
    assert rows["Qwen2.5-7B-Instruct, as it ran"][1] == f"{18 - failed} of 18"


def test_missing_closing_brackets_are_repaired_but_nothing_else_is_guessed():
    assert extract_json('{"rule": {"type": "all", "children": [{"a": "}"}]}') == {
        "rule": {"type": "all", "children": [{"a": "}"}]}
    }
    assert extract_json('Here: {"a": 1} done') == {"a": 1}
    with pytest.raises(ValueError):
        extract_json("{a: 1")


def test_markdown_report():
    text = markdown({"x": {"title": "T", "generated_on": "2026-01-01", "environment": "e", "dataset": "d",
                           "tables": [{"title": "t", "columns": ["a", "b"], "rows": [["x", 0.5], ["y", None]]}],
                           "limitations": ["small"]}})  # fmt: skip
    assert "| x | 0.500 |" in text and "| y | - |" in text and re.search(r"- small", text)
