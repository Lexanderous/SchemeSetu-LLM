import json

from schemesetu.corpus import load_all_guidelines, load_gold_rules, load_guideline
from schemesetu.evaluation.metrics import canonical_literals, rule_extraction_prf
from schemesetu.extraction.confidence import cross_validate, default_model, injection_examples
from schemesetu.extraction.llm_extractor import LLMExtractor
from schemesetu.extraction.numbers import numbers_in
from schemesetu.extraction.pattern import PatternExtractor
from schemesetu.extraction.pipeline import extract_document
from schemesetu.extraction.verifier import check_condition
from schemesetu.llm import ScriptedBackend, extract_json


def test_indian_number_parsing():
    assert 250000.0 in numbers_in("must not exceed Rs 2,50,000")
    assert 900000.0 in numbers_in("no more than Rs 9 lakh in a year")
    assert 150000.0 in numbers_in("Rs 1.5 lakh")


def test_gold_quotes_are_verbatim_and_both_corpora_agree():
    for corpus in ("dev", "heldout"):
        docs = load_all_guidelines(corpus)
        for sid, rules in load_gold_rules(corpus).items():
            for c in rules.conditions():
                assert c.citation.quote in docs[sid].section_text(c.citation.section), (corpus, sid, c)
    dev, held = load_gold_rules("dev"), load_gold_rules("heldout")
    assert {s: canonical_literals(r) for s, r in dev.items()} == {s: canonical_literals(r) for s, r in held.items()}


def test_pattern_extractor_quality_on_dev():
    gold = load_gold_rules("dev")
    ex = PatternExtractor()
    tp = fp = fn = 0
    for sid, doc in load_all_guidelines("dev").items():
        prf = rule_extraction_prf(gold[sid], ex.extract(doc))
        tp, fp, fn = tp + prf.tp, fp + prf.fp, fn + prf.fn
    assert tp / (tp + fn) > 0.9


def test_verifier_flags_fabricated_quote():
    gold = load_gold_rules("dev")["atal_pension"]
    doc = load_guideline("atal_pension")
    cond = gold.conditions()[0]
    assert not check_condition(cond, False, doc).hard_failures
    bad = cond.model_copy(update={"citation": cond.citation.model_copy(update={"quote": "aged 18 to 60 years"})})
    assert check_condition(bad, False, doc).hard_failures


def test_confidence_model_separates_errors():
    report = cross_validate(injection_examples())
    assert report["auroc"] > 0.9
    assert report["auto_accept_precision"] >= 0.95


def test_extract_json_tolerates_prose_and_fences():
    assert extract_json('Sure:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('result {"rule": {"x": [1, 2]}} done') == {"rule": {"x": [1, 2]}}


def _gold_responder(corpus):
    gold = load_gold_rules(corpus)

    def respond(messages):
        last = messages[-1]["content"]
        if messages[0]["content"].startswith("You audit"):
            n = last.count(" | clause ")
            return json.dumps({"verdicts": [{"id": i, "supported": True, "reason": "ok"} for i in range(n)]})
        for sid, doc in load_all_guidelines(corpus).items():
            if doc.title in last:
                return "Here is the rule:\n" + json.dumps({"rule": gold[sid].rule.model_dump(mode="json")})
        return "{}"

    return respond


def test_llm_extractor_pipeline_with_scripted_backend():
    backend = ScriptedBackend(_gold_responder("dev"))
    ex = LLMExtractor(backend, n_samples=2)
    doc = load_guideline("pm_ujjwala")
    result = extract_document(ex, doc, default_model())
    assert result.status == "auto_approved"
    assert canonical_literals(result.scheme_rules()) == canonical_literals(load_gold_rules()["pm_ujjwala"])
    assert all(c.features["sample_agreement"] == 1.0 for c in result.clauses)


def test_llm_extractor_repairs_invalid_output():
    gold = load_gold_rules()["pmjjby"]
    state = {"n": 0}

    def respond(messages):
        if messages[0]["content"].startswith("You audit"):
            return '{"verdicts": []}'
        state["n"] += 1
        if state["n"] == 1:
            return '{"rule": {"type": "condition", "field": "salary", "op": "eq", "value": 1, "citation": {"section": "3.1", "quote": "x"}}}'
        return json.dumps({"rule": gold.rule.model_dump(mode="json")})

    ex = LLMExtractor(ScriptedBackend(respond), n_samples=1, use_verifier=False)
    out = ex.extract_detailed(load_guideline("pmjjby"))
    assert out.repairs == 1
    assert out.rules is not None and out.rules.digest() == gold.digest()


def test_coverage_check_flags_missing_requirements():
    gold = load_gold_rules()["atal_pension"]
    partial = gold.model_copy(update={"rule": gold.rule.children[0]})

    class Partial:
        name = "partial"

        def extract(self, doc):
            return partial

    result = extract_document(Partial(), load_guideline("atal_pension"))
    assert result.status == "needs_review"
    assert "3.2" in result.uncovered_clauses
