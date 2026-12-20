from schemesetu.corpus import load_guideline
from schemesetu.engine import evaluate
from schemesetu.explain import check_faithfulness, explain
from schemesetu.ontology import normalise_profile
from schemesetu.questioning import Interviewer, simulate_interview
from schemesetu.synth import generate_population, mask_profiles


def test_interview_reaches_full_profile_verdicts(gold):
    pop = generate_population(600, seed=1)
    users = generate_population(15, seed=2)
    for strategy in ("info_gain", "fixed"):
        iv = Interviewer(gold, pop, strategy=strategy)
        for u in users:
            sim = simulate_interview(iv, u)
            assert sim["consistent_with_full_profile"]
            assert sim["questions"] <= 21


def test_info_gain_not_worse_than_fixed_on_average(gold):
    pop = generate_population(1500, seed=3)
    users = generate_population(40, seed=4)
    ig = Interviewer(gold, pop, strategy="info_gain")
    fx = Interviewer(gold, pop, strategy="fixed")
    mean_ig = sum(simulate_interview(ig, u)["questions"] for u in users) / len(users)
    mean_fx = sum(simulate_interview(fx, u)["questions"] for u in users) / len(users)
    assert mean_ig <= mean_fx + 0.25


def test_template_explanations_are_faithful(gold):
    profiles = mask_profiles(generate_population(60, seed=9), seed=9)
    for p in profiles:
        for sid, rules in gold.items():
            res = evaluate(rules, p)
            doc = load_guideline(sid)
            report = check_faithfulness(explain(res, doc.short_name), res, p, doc)
            assert report.faithful, (sid, report.issues)


def test_faithfulness_catches_hallucinations(gold):
    p = normalise_profile({"age": 33, "has_bank_account": True, "is_income_taxpayer": False})
    res = evaluate(gold["atal_pension"], p)
    doc = load_guideline("atal_pension")
    bad = check_faithfulness("You are not eligible because the age limit is 45 years [5.1].", res, p, doc)
    assert not bad.faithful
    assert len(bad.issues) == 3  # wrong verdict, wrong clause, invented number
