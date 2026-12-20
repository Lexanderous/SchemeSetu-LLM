import pytest

from schemesetu.dsl import SchemeRules
from schemesetu.engine import Tri, Verdict, evaluate, issue_certificate, verify_certificate
from schemesetu.ontology import normalise_profile


def cond(field, op, value, section="3.1"):
    return {
        "type": "condition",
        "field": field,
        "op": op,
        "value": value,
        "citation": {"section": section, "quote": "q"},
    }


def test_kleene_and_or_not():
    rules = SchemeRules(
        scheme_id="t",
        rule={
            "type": "all",
            "children": [
                cond("age", "gte", 18),
                {"type": "any", "children": [cond("is_bpl", "eq", True), cond("age", "gte", 70)]},
                {"type": "not", "child": cond("is_income_taxpayer", "eq", True)},
            ],
        },
    )
    assert evaluate(rules, {"age": 30, "is_bpl": True, "is_income_taxpayer": False}).verdict is Verdict.ELIGIBLE
    assert evaluate(rules, {"age": 30, "is_bpl": True, "is_income_taxpayer": True}).verdict is Verdict.NOT_ELIGIBLE
    # unknown taxpayer status -> needs more info, and only that field is reported missing
    res = evaluate(rules, {"age": 30, "is_bpl": True})
    assert res.verdict is Verdict.NEEDS_MORE_INFO
    assert res.missing_fields == ["is_income_taxpayer"]
    # FALSE dominates AND even with unknowns
    assert evaluate(rules, {"age": 10}).verdict is Verdict.NOT_ELIGIBLE
    # TRUE dominates OR even with unknowns (age 75 satisfies the senior route)
    res = evaluate(rules, {"age": 75, "is_income_taxpayer": False})
    assert res.verdict is Verdict.ELIGIBLE
    assert res.trace.children[1].status is Tri.TRUE


def test_derived_monthly_income(gold):
    p = normalise_profile({"annual_income": 150000})
    assert p["monthly_income"] == 12500
    base = {"occupation": "unorganised_worker", "age": 30, "is_epfo_member": False, "is_income_taxpayer": False}
    assert evaluate(gold["pm_sym"], normalise_profile({**base, "annual_income": 150000})).verdict is Verdict.ELIGIBLE
    assert (
        evaluate(gold["pm_sym"], normalise_profile({**base, "annual_income": 240000})).verdict is Verdict.NOT_ELIGIBLE
    )


def test_type_checking_rejects_bad_rules():
    with pytest.raises(ValueError):
        SchemeRules(scheme_id="t", rule=cond("unknown_field", "eq", 1))
    with pytest.raises(ValueError):
        SchemeRules(scheme_id="t", rule=cond("gender", "gte", "female"))
    with pytest.raises(ValueError):
        SchemeRules(scheme_id="t", rule=cond("gender", "eq", "robot"))


def test_certificate_roundtrip_and_tamper(gold):
    rules = gold["atal_pension"]
    profile = normalise_profile({"age": 30, "has_bank_account": True, "is_income_taxpayer": False, "gender": "male"})
    res = evaluate(rules, profile)
    cert = issue_certificate(rules, profile, res)
    assert "gender" not in cert["facts"]  # only facts the rule depends on
    assert verify_certificate(rules, cert) == (True, "verified")
    forged = {**cert, "verdict": "not_eligible"}
    assert verify_certificate(rules, forged)[0] is False
    other = gold["pmjjby"]
    assert verify_certificate(other, cert)[0] is False


def test_gold_rules_cover_all_schemes(gold):
    assert len(gold) == 18
    for rules in gold.values():
        assert rules.conditions()
