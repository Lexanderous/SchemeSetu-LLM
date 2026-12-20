"""Author the gold (human-verified) rule sets for all 18 schemes.

Gold rules are written by hand from the guideline documents in data/guidelines and
serve as the reference for rule-extraction F1 and as the labelling oracle for the
synthetic evaluation profiles. Every quote is checked to occur verbatim in the
cited section before a file is written.

Run:  python scripts/build_gold_rules.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from schemesetu.corpus import load_guideline  # noqa: E402
from schemesetu.dsl import SchemeRules  # noqa: E402


def C(field, op, value, section, quote):  # noqa: N802
    return {
        "type": "condition",
        "field": field,
        "op": op,
        "value": value,
        "citation": {"section": section, "quote": quote},
    }


def ALL(*children):  # noqa: N802
    return {"type": "all", "children": list(children)}


def ANY(*children):  # noqa: N802
    return {"type": "any", "children": list(children)}


def NOT(child):  # noqa: N802
    return {"type": "not", "child": child}


GOLD = {
    "pm_kisan": ALL(
        C("occupation", "eq", "farmer", "3.1", "must be a farmer engaged in cultivation"),
        C("land_holding_hectares", "gt", 0, "3.2", "must own cultivable land"),
        NOT(
            C(
                "is_income_taxpayer",
                "eq",
                True,
                "4.1",
                "any member paid income tax in the last assessment year are not eligible",
            )
        ),
        NOT(C("is_govt_employee", "eq", True, "4.2", "Serving or retired government employees")),
    ),
    "pm_jay": ANY(
        C(
            "is_bpl",
            "eq",
            True,
            "3.1",
            "Households listed as deprived in the Below Poverty Line (BPL) or deprivation list are eligible",
        ),
        C("age", "gte", 70, "3.2", "all senior citizens aged 70 years and above are eligible"),
    ),
    "pmay_g": ALL(
        C("residence", "eq", "rural", "3.1", "The household must reside in a rural area"),
        C("is_bpl", "eq", True, "3.2", "must be listed as Below Poverty Line (BPL)"),
        NOT(C("has_pucca_house", "eq", True, "4.1", "Households that own a pucca house are not eligible")),
        NOT(C("is_income_taxpayer", "eq", True, "4.2", "Households with any member paying income tax are excluded")),
    ),
    "pmay_u": ALL(
        C("residence", "eq", "urban", "3.1", "The family must live in an urban area"),
        C("annual_income", "lte", 900000, "3.2", "The annual household income must not exceed Rs 9,00,000"),
        NOT(
            C("has_pucca_house", "eq", True, "4.1", "Families who own a pucca house anywhere in India are not eligible")
        ),
    ),
    "pm_ujjwala": ALL(
        C("gender", "eq", "female", "3.1", "The applicant must be a woman"),
        C("age", "gte", 18, "3.2", "The applicant must be 18 years of age or above"),
        ANY(
            C("is_bpl", "eq", True, "3.3", "must belong to a Below Poverty Line (BPL) family"),
            C("social_category", "in", ["sc", "st"], "3.3", "must belong to a Scheduled Caste or Scheduled Tribe"),
        ),
        NOT(
            C(
                "has_lpg_connection",
                "eq",
                True,
                "4.1",
                "There should be no existing LPG connection in the same household",
            )
        ),
    ),
    "sukanya_samriddhi": C(
        "has_girl_child_under_10", "eq", True, "3.1", "parent or legal guardian of a girl child below 10 years of age"
    ),
    "atal_pension": ALL(
        C("age", "gte", 18, "3.1", "between 18 and 40 years of age"),
        C("age", "lte", 40, "3.1", "between 18 and 40 years of age"),
        C("has_bank_account", "eq", True, "3.2", "must hold a savings bank account or a post office savings account"),
        NOT(
            C(
                "is_income_taxpayer",
                "eq",
                True,
                "4.1",
                "a citizen who is or has been an income tax payer is not eligible to join",
            )
        ),
    ),
    "pmjjby": ALL(
        C("age", "gte", 18, "3.1", "Persons aged 18 to 50 years are eligible"),
        C("age", "lte", 50, "3.1", "Persons aged 18 to 50 years are eligible"),
        C("has_bank_account", "eq", True, "3.2", "must have a savings bank account or a post office account"),
    ),
    "pmsby": ALL(
        C("age", "gte", 18, "3.1", "in the age group of 18 to 70 years"),
        C("age", "lte", 70, "3.1", "in the age group of 18 to 70 years"),
        C("has_bank_account", "eq", True, "3.2", "must have a savings bank account or a post office account"),
    ),
    "pm_sym": ALL(
        C("occupation", "eq", "unorganised_worker", "3.1", "must be an unorganised worker"),
        C("age", "gte", 18, "3.2", "The entry age must be between 18 and 40 years"),
        C("age", "lte", 40, "3.2", "The entry age must be between 18 and 40 years"),
        C("monthly_income", "lte", 15000, "3.3", "The monthly income must be Rs 15,000 or less"),
        NOT(C("is_epfo_member", "eq", True, "4.1", "Persons covered under EPFO, ESIC or NPS are not eligible")),
        NOT(C("is_income_taxpayer", "eq", True, "4.2", "An income tax payer is not eligible")),
    ),
    "ignoaps": ALL(
        C("age", "gte", 60, "3.1", "The applicant must be 60 years of age or above"),
        C("is_bpl", "eq", True, "3.2", "must belong to a household below the poverty line (BPL)"),
    ),
    "ignwps": ALL(
        C("gender", "eq", "female", "3.1", "The applicant must be a widow"),
        C("marital_status", "eq", "widowed", "3.1", "The applicant must be a widow"),
        C("age", "gte", 40, "3.2", "must be aged between 40 and 79 years"),
        C("age", "lte", 79, "3.2", "must be aged between 40 and 79 years"),
        C("is_bpl", "eq", True, "3.3", "must belong to a household below the poverty line (BPL)"),
    ),
    "igndps": ALL(
        C("disability_percent", "gte", 80, "3.1", "severe or multiple disabilities of 80 percent or more"),
        C("age", "gte", 18, "3.2", "must be aged between 18 and 79 years"),
        C("age", "lte", 79, "3.2", "must be aged between 18 and 79 years"),
        C("is_bpl", "eq", True, "3.3", "must belong to a household below the poverty line (BPL)"),
    ),
    "post_matric_sc": ALL(
        C("social_category", "eq", "sc", "3.1", "The student must belong to a Scheduled Caste"),
        C("education_level", "eq", "post_matric", "3.2", "must be studying in a post-matric course"),
        C("annual_income", "lte", 250000, "3.3", "must not exceed Rs 2,50,000"),
    ),
    "pmmvy": ALL(
        C("gender", "eq", "female", "3.1", "The beneficiary must be a pregnant woman"),
        C("is_pregnant", "eq", True, "3.1", "The beneficiary must be a pregnant woman"),
        C("age", "gte", 19, "3.2", "The beneficiary must be 19 years of age or older"),
        C("num_children", "eq", 0, "3.3", "the woman must have no living children"),
        NOT(
            C(
                "is_govt_employee",
                "eq",
                True,
                "4.1",
                "in regular employment with the Central or State Government or a PSU are excluded",
            )
        ),
    ),
    "standup_india": ALL(
        C("age", "gte", 18, "3.1", "The entrepreneur must be 18 years of age or above"),
        C("is_starting_new_enterprise", "eq", True, "3.2", "Loans are available only for a greenfield enterprise"),
        ANY(
            C("gender", "eq", "female", "3.3", "The entrepreneur must be a woman"),
            C("social_category", "in", ["sc", "st"], "3.3", "must belong to a Scheduled Caste or Scheduled Tribe"),
        ),
    ),
    "pm_svanidhi": C("occupation", "eq", "street_vendor", "3.1", "The applicant must be a street vendor or hawker"),
    "mgnrega": ALL(
        C("residence", "eq", "rural", "3.1", "The household must live in a rural area"),
        C("age", "gte", 18, "3.2", "persons 18 years of age or above"),
    ),
}


# Held-out paraphrased corpus: same eligibility logic, different wording and structure.
GOLD_HELDOUT = {
    "pm_kisan": ALL(
        C("occupation", "eq", "farmer", "2.1", "Cultivators who till the land as their primary livelihood"),
        C("land_holding_hectares", "gt", 0, "2.2", "Only families holding agricultural land recorded in their name"),
        NOT(
            C(
                "is_income_taxpayer",
                "eq",
                True,
                "3.1",
                "filed an income tax return as a taxpayer in the previous assessment year",
            )
        ),
        NOT(
            C(
                "is_govt_employee",
                "eq",
                True,
                "3.2",
                "serving in, or have retired from, a Central or State government job are not covered",
            )
        ),
    ),
    "pm_jay": ANY(
        C("is_bpl", "eq", True, "2.2", "the household appears in the poverty (BPL) deprivation list"),
        C("age", "gte", 70, "2.3", "any person who has completed 70 years, whatever the family income"),
    ),
    "pmay_g": ALL(
        C("residence", "eq", "rural", "2.1", "Applicant households must be village residents"),
        C("is_bpl", "eq", True, "2.2", "should figure in the BPL list"),
        NOT(C("has_pucca_house", "eq", True, "3.1", "already has a permanent pucca dwelling cannot be assisted")),
        NOT(
            C(
                "is_income_taxpayer",
                "eq",
                True,
                "3.2",
                "A household in which someone pays income tax cannot be assisted",
            )
        ),
    ),
    "pmay_u": ALL(
        C("residence", "eq", "urban", "2.1", "Applicants must be residents of a city or town"),
        C(
            "annual_income",
            "lte",
            900000,
            "2.2",
            "Household earnings from all sources should be no more than Rs 9 lakh in a year",
        ),
        NOT(
            C(
                "has_pucca_house",
                "eq",
                True,
                "3.1",
                "Families that own a pucca dwelling anywhere in the country are not eligible",
            )
        ),
    ),
    "pm_ujjwala": ALL(
        C("gender", "eq", "female", "2.1", "in the name of an adult female member"),
        C("age", "gte", 18, "2.1", "who should have completed 18 years"),
        ANY(
            C("is_bpl", "eq", True, "2.2", "from a poor household on the BPL list"),
            C(
                "social_category",
                "in",
                ["sc", "st"],
                "2.2",
                "applicants from SC or ST communities qualify without the BPL requirement",
            ),
        ),
        NOT(
            C(
                "has_lpg_connection",
                "eq",
                True,
                "3.1",
                "Households that already hold any LPG connection cannot get another",
            )
        ),
    ),
    "sukanya_samriddhi": C(
        "has_girl_child_under_10", "eq", True, "2.1", "in the name of a daughter who has not yet turned 10"
    ),
    "atal_pension": ALL(
        C("age", "gte", 18, "2.1", "Minimum joining age is 18 years"),
        C("age", "lte", 40, "2.1", "maximum joining age is 40 years"),
        C("has_bank_account", "eq", True, "2.2", "A savings account with a bank or post office is required"),
        NOT(
            C("is_income_taxpayer", "eq", True, "3.1", "persons who are or were liable to pay income tax cannot enrol")
        ),
    ),
    "pmjjby": ALL(
        C("age", "gte", 18, "2.1", "Enrolment is open from 18 years up to 50 years of age"),
        C("age", "lte", 50, "2.1", "Enrolment is open from 18 years up to 50 years of age"),
        C("has_bank_account", "eq", True, "2.2", "Subscribers need a savings account in a bank or post office"),
    ),
    "pmsby": ALL(
        C("age", "gte", 18, "2.1", "Minimum age 18 years"),
        C("age", "lte", 70, "2.1", "maximum age 70 years"),
        C("has_bank_account", "eq", True, "2.2", "Subscribers need a savings account in a bank or post office"),
    ),
    "pm_sym": ALL(
        C("occupation", "eq", "unorganised_worker", "2.1", "Meant for workers in the unorganised sector"),
        C("age", "gte", 18, "2.2", "Joining age: 18 to 40 years"),
        C("age", "lte", 40, "2.2", "Joining age: 18 to 40 years"),
        C("monthly_income", "lte", 15000, "2.3", "Earnings should be Rs 15,000 per month or below"),
        NOT(C("is_epfo_member", "eq", True, "3.1", "Members of EPFO, ESIC or NPS are excluded")),
        NOT(C("is_income_taxpayer", "eq", True, "3.2", "Income tax payers are excluded")),
    ),
    "ignoaps": ALL(
        C("age", "gte", 60, "2.1", "Senior citizens who have completed 60 years qualify"),
        C("is_bpl", "eq", True, "2.2", "Only members of BPL households are covered"),
    ),
    "ignwps": ALL(
        C("gender", "eq", "female", "2.1", "Women whose husband has died are covered"),
        C("marital_status", "eq", "widowed", "2.1", "Women whose husband has died are covered"),
        C("age", "gte", 40, "2.2", "Age should be from 40 years up to 79 years"),
        C("age", "lte", 79, "2.2", "Age should be from 40 years up to 79 years"),
        C("is_bpl", "eq", True, "2.3", "Only members of BPL households are covered"),
    ),
    "igndps": ALL(
        C("disability_percent", "gte", 80, "2.1", "a disability level of at least 80 percent"),
        C("age", "gte", 18, "2.2", "Age should be from 18 years up to 79 years"),
        C("age", "lte", 79, "2.2", "Age should be from 18 years up to 79 years"),
        C("is_bpl", "eq", True, "2.3", "Only members of BPL households are covered"),
    ),
    "post_matric_sc": ALL(
        C("social_category", "eq", "sc", "2.1", "Open to students from Scheduled Caste communities only"),
        C("education_level", "eq", "post_matric", "2.2", "enrolled in Class 11 or above"),
        C("annual_income", "lte", 250000, "2.3", "Family income should be up to Rs 2.5 lakh per annum"),
    ),
    "pmmvy": ALL(
        C("gender", "eq", "female", "2.1", "Expectant mothers are covered"),
        C("is_pregnant", "eq", True, "2.1", "Expectant mothers are covered"),
        C("age", "gte", 19, "2.2", "Minimum age at registration is 19 years"),
        C("num_children", "eq", 0, "2.3", "women who already have a living child do not qualify"),
        NOT(
            C(
                "is_govt_employee",
                "eq",
                True,
                "3.1",
                "Women holding regular jobs in Central or State government or public sector undertakings are excluded",
            )
        ),
    ),
    "standup_india": ALL(
        C("age", "gte", 18, "2.1", "at least 18 years old"),
        C(
            "is_starting_new_enterprise",
            "eq",
            True,
            "2.2",
            "Finance is given only for first-time ventures, meaning greenfield projects",
        ),
        ANY(
            C("gender", "eq", "female", "2.3", "either a woman entrepreneur or an SC/ST entrepreneur"),
            C("social_category", "in", ["sc", "st"], "2.3", "either a woman entrepreneur or an SC/ST entrepreneur"),
        ),
    ),
    "pm_svanidhi": C(
        "occupation",
        "eq",
        "street_vendor",
        "2.1",
        "Vendors who sell goods or services on streets, footpaths or in public spaces",
    ),
    "mgnrega": ALL(
        C("residence", "eq", "rural", "2.1", "a household residing in a village"),
        C("age", "gte", 18, "2.1", "Any adult member (aged 18 or more)"),
    ),
}


def build(corpus: str, gold: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for scheme_id, rule in gold.items():
        doc = load_guideline(scheme_id, corpus)
        rules = SchemeRules(scheme_id=scheme_id, rule=rule, extracted_by="gold")
        for cond in rules.conditions():
            section_text = doc.section_text(cond.citation.section)
            if cond.citation.quote not in section_text:
                raise SystemExit(f"{scheme_id}: quote not in section {cond.citation.section}: {cond.citation.quote!r}")
        path = out_dir / f"{scheme_id}.json"
        path.write_text(json.dumps(rules.model_dump(mode="json"), indent=2) + "\n")
    print(f"wrote {len(gold)} gold rule sets to {out_dir.relative_to(ROOT)}")


def main() -> None:
    build("dev", GOLD, ROOT / "data" / "rules" / "gold")
    build("heldout", GOLD_HELDOUT, ROOT / "data" / "rules" / "gold_heldout")


if __name__ == "__main__":
    main()
