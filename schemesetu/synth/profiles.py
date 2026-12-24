"""Synthetic citizen profiles.

Profiles are drawn from a mixture of archetypes (smallholder farmer, elderly person,
student, expectant mother, street vendor, unorganised worker, widow, person with a
disability, first-time entrepreneur, urban salaried worker, general household) with
correlated attributes, so that every scheme has a meaningful share of eligible,
ineligible and borderline applicants. All profiles are fictional.
"""

from __future__ import annotations

import random
from typing import Any

from schemesetu.ontology import STATES, V1_FIELDS, normalise_profile

ARCHETYPES: list[tuple[str, float]] = [
    ("general", 0.12),
    ("farmer", 0.12),
    ("elderly", 0.10),
    ("student", 0.09),
    ("expectant_mother", 0.08),
    ("street_vendor", 0.07),
    ("unorganised_worker", 0.10),
    ("widow", 0.09),
    ("disabled", 0.08),
    ("entrepreneur", 0.07),
    ("urban_salaried", 0.08),
]


def _income(rng: random.Random, low: int, high: int) -> int:
    # log-uniform, rounded to the nearest 1,000 rupees
    import math

    v = math.exp(rng.uniform(math.log(low), math.log(high)))
    return int(round(v / 1000.0) * 1000)


def sample_profile(rng: random.Random) -> dict[str, Any]:
    arche = rng.choices([a for a, _ in ARCHETYPES], weights=[w for _, w in ARCHETYPES])[0]
    p: dict[str, Any] = {}
    p["gender"] = rng.choices(["female", "male", "transgender"], weights=[0.49, 0.49, 0.02])[0]
    p["residence"] = rng.choices(["rural", "urban"], weights=[0.65, 0.35])[0]
    p["social_category"] = rng.choices(["general", "obc", "sc", "st"], weights=[0.30, 0.41, 0.19, 0.10])[0]
    p["age"] = rng.randint(18, 75)
    p["occupation"] = rng.choice(["salaried", "self_employed", "unemployed", "homemaker", "unorganised_worker"])
    p["annual_income"] = _income(rng, 40_000, 1_500_000)
    p["disability_percent"] = 0
    p["is_pregnant"] = False
    p["education_level"] = rng.choice(["none", "school", "graduate"])
    p["is_starting_new_enterprise"] = rng.random() < 0.05
    p["land_holding_hectares"] = 0.0

    if arche == "farmer":
        p["occupation"] = "farmer"
        p["residence"] = "rural" if rng.random() < 0.95 else "urban"
        p["land_holding_hectares"] = round(rng.choice([0.0, 0.0]) if rng.random() < 0.15 else rng.uniform(0.2, 6.0), 2)
        p["annual_income"] = _income(rng, 30_000, 700_000)
        p["age"] = rng.randint(20, 75)
    elif arche == "elderly":
        p["age"] = rng.randint(58, 92)
        p["occupation"] = rng.choice(["retired", "unemployed", "farmer", "homemaker"])
        p["annual_income"] = _income(rng, 20_000, 600_000)
    elif arche == "student":
        p["age"] = rng.randint(15, 26)
        p["occupation"] = "student"
        p["education_level"] = rng.choices(["school", "post_matric", "graduate"], weights=[0.2, 0.65, 0.15])[0]
        p["annual_income"] = _income(rng, 40_000, 900_000)
        p["social_category"] = rng.choices(["general", "obc", "sc", "st"], weights=[0.25, 0.30, 0.35, 0.10])[0]
    elif arche == "expectant_mother":
        p["gender"] = "female"
        p["age"] = rng.randint(17, 36)
        p["is_pregnant"] = rng.random() < 0.85
        p["occupation"] = rng.choice(["homemaker", "unorganised_worker", "salaried", "farmer"])
        p["annual_income"] = _income(rng, 30_000, 800_000)
    elif arche == "street_vendor":
        p["occupation"] = "street_vendor"
        p["residence"] = "urban" if rng.random() < 0.85 else "rural"
        p["annual_income"] = _income(rng, 40_000, 300_000)
    elif arche == "unorganised_worker":
        p["occupation"] = "unorganised_worker"
        p["age"] = rng.randint(18, 55)
        p["annual_income"] = _income(rng, 40_000, 320_000)
    elif arche == "widow":
        p["gender"] = "female"
        p["age"] = rng.randint(30, 85)
        p["annual_income"] = _income(rng, 15_000, 220_000)
    elif arche == "disabled":
        p["disability_percent"] = rng.choice([40, 50, 60, 75, 80, 85, 90, 100])
        p["age"] = rng.randint(12, 85)
        p["annual_income"] = _income(rng, 15_000, 250_000)
    elif arche == "entrepreneur":
        p["is_starting_new_enterprise"] = True
        p["occupation"] = rng.choice(["self_employed", "unemployed", "salaried"])
        p["age"] = rng.randint(17, 55)
        p["gender"] = rng.choices(["female", "male"], weights=[0.5, 0.5])[0]
        p["annual_income"] = _income(rng, 100_000, 2_000_000)
    elif arche == "urban_salaried":
        p["occupation"] = "salaried"
        p["residence"] = "urban"
        p["age"] = rng.randint(22, 60)
        p["annual_income"] = _income(rng, 200_000, 3_000_000)

    age = p["age"]
    # marital status
    if arche == "widow":
        p["marital_status"] = "widowed" if rng.random() < 0.9 else "married"
    elif age < 21:
        p["marital_status"] = "single"
    elif arche == "expectant_mother":
        p["marital_status"] = "married"
    else:
        p["marital_status"] = rng.choices(
            ["single", "married", "widowed", "divorced"],
            weights=[0.15, 0.72, 0.10 if age > 50 else 0.03, 0.03],
        )[0]

    # children
    if p["marital_status"] == "single" or age < 20:
        p["num_children"] = 0
    elif arche == "expectant_mother":
        p["num_children"] = rng.choices([0, 1, 2], weights=[0.65, 0.25, 0.10])[0]
    else:
        p["num_children"] = rng.choices([0, 1, 2, 3, 4], weights=[0.15, 0.25, 0.35, 0.15, 0.10])[0]
    p["has_girl_child_under_10"] = bool(p["num_children"] > 0 and 20 <= age <= 50 and rng.random() < 0.35)

    if p["gender"] != "female" or age > 48:
        p["is_pregnant"] = False

    income = p["annual_income"]
    p["is_bpl"] = rng.random() < (
        0.80 if income < 100_000 else 0.40 if income < 180_000 else 0.08 if income < 300_000 else 0.01
    )
    p["is_income_taxpayer"] = rng.random() < (0.0 if income < 300_000 else 0.35 if income < 700_000 else 0.85)
    p["is_govt_employee"] = p["occupation"] in ("salaried", "retired") and rng.random() < 0.18
    p["is_epfo_member"] = p["occupation"] == "salaried" and rng.random() < 0.65 or p["is_govt_employee"]
    p["has_bank_account"] = rng.random() < (0.97 if income > 150_000 else 0.85)
    p["has_pucca_house"] = rng.random() < (0.35 if p["is_bpl"] else 0.85 if income > 500_000 else 0.6)
    p["has_lpg_connection"] = rng.random() < (0.45 if p["is_bpl"] else 0.9)
    if p["occupation"] != "student" and p["education_level"] == "post_matric":
        p["education_level"] = "school"
    return p


def add_v2_fields(p: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    """Fields the live catalogue needs. Drawn from a separate stream so v1 populations stay bit-identical."""
    p["state"] = "west_bengal" if rng.random() < 0.55 else rng.choice([s for s in STATES if s != "west_bengal"])
    age = p["age"]
    if p["occupation"] == "student" or age < 18:
        p["school_class"] = min(13, max(6, age - 5)) if age <= 18 else 13
    else:
        p["school_class"] = 0
    p["attends_govt_school"] = 0 < p["school_class"] <= 12 and rng.random() < 0.8
    p["is_getting_married"] = p["marital_status"] == "single" and 18 <= age <= 35 and rng.random() < 0.3
    p["is_recorded_sharecropper"] = p["occupation"] == "farmer" and rng.random() < (
        0.5 if p["land_holding_hectares"] == 0 else 0.05
    )
    return p


def generate_population(n: int, seed: int = 0, extended: bool = False) -> list[dict[str, Any]]:
    """`extended` adds the fields used by the live catalogue, including some younger students."""
    rng, extra = random.Random(seed), random.Random(seed + 10_007)
    out = []
    for _ in range(n):
        p = sample_profile(rng)
        if extended:
            if p["occupation"] == "student" and extra.random() < 0.6:
                p.update(age=extra.randint(12, 18), education_level="school", marital_status="single", num_children=0)
                p.update(is_pregnant=False, has_girl_child_under_10=False)
            add_v2_fields(p, extra)
        out.append(normalise_profile(p))
    return out


def mask_profiles(
    profiles: list[dict[str, Any]], seed: int = 0, p_mask: float = 0.35, max_masked: int = 3
) -> list[dict[str, Any]]:
    """Hide a few answers in a share of profiles to exercise the needs-more-information path."""
    rng = random.Random(seed)
    maskable = [f.name for f in V1_FIELDS if not f.is_derived]
    out = []
    for prof in profiles:
        prof = dict(prof)
        if rng.random() < p_mask:
            for field in rng.sample(maskable, rng.randint(1, max_masked)):
                prof.pop(field, None)
                if field == "annual_income":
                    prof.pop("monthly_income", None)
        out.append(prof)
    return out
