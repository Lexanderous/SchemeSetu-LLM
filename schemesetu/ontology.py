"""Citizen profile ontology.

Every rule in SchemeSetu may only reference fields declared here. The ontology is
the contract between the LLM rule compiler, the deterministic engine and the
adaptive interviewer: it defines types, allowed values, the question text shown
to users, and lexical cues the verifiers use to ground extracted rules in text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class FieldType(str, Enum):
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    ENUM = "enum"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    type: FieldType
    question: str
    description: str
    values: tuple[str, ...] = ()
    unit: str | None = None
    cues: tuple[str, ...] = ()
    derived_from: str | None = None
    # Buckets are used by the interviewer to discretise numeric answers when
    # estimating information gain. Values are upper bounds (inclusive).
    buckets: tuple[float, ...] = field(default_factory=tuple)
    # Schema version that introduced the field. The v1 benchmark only uses version 1 fields, so its numbers stay
    # comparable when the live catalogue needs new ones.
    since: int = 1

    @property
    def is_derived(self) -> bool:
        return self.derived_from is not None

    def json_type(self) -> dict[str, Any]:
        if self.type is FieldType.INT:
            return {"type": "integer"}
        if self.type is FieldType.FLOAT:
            return {"type": "number"}
        if self.type is FieldType.BOOL:
            return {"type": "boolean"}
        return {"type": "string", "enum": list(self.values)}


STATES: tuple[str, ...] = (
    "andhra_pradesh", "arunachal_pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
    "himachal_pradesh", "jharkhand", "karnataka", "kerala", "madhya_pradesh", "maharashtra", "manipur", "meghalaya",
    "mizoram", "nagaland", "odisha", "punjab", "rajasthan", "sikkim", "tamil_nadu", "telangana", "tripura",
    "uttar_pradesh", "uttarakhand", "west_bengal", "andaman_and_nicobar_islands", "chandigarh",
    "dadra_and_nagar_haveli_and_daman_and_diu", "delhi", "jammu_and_kashmir", "ladakh", "lakshadweep", "puducherry",
)  # fmt: skip

FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "age",
        FieldType.INT,
        "How old are you (in completed years)?",
        "Age of the applicant in years.",
        unit="years",
        cues=("age", "aged", "years", "year old"),
        buckets=(9, 17, 18, 39, 40, 49, 50, 59, 69, 79, 120),
    ),
    FieldSpec(
        "gender",
        FieldType.ENUM,
        "What is your gender?",
        "Gender of the applicant.",
        values=("female", "male", "transgender"),
        cues=("woman", "women", "female", "girl", "mother", "widow", "male", "men"),
    ),
    FieldSpec(
        "residence",
        FieldType.ENUM,
        "Do you live in a rural or an urban area?",
        "Area of residence.",
        values=("rural", "urban"),
        cues=("rural", "urban", "village", "town", "city"),
    ),
    FieldSpec(
        "annual_income",
        FieldType.INT,
        "What is your total annual household income in rupees?",
        "Total annual household income in INR.",
        unit="INR/year",
        cues=("income", "earning", "annual", "lakh", "rs", "rupees"),
        buckets=(60000, 120000, 180000, 250000, 300000, 600000, 900000, 1800000, 10**9),
    ),
    FieldSpec(
        "monthly_income",
        FieldType.INT,
        "",
        "Monthly household income in INR (derived from annual income).",
        unit="INR/month",
        cues=("monthly", "per month", "income"),
        derived_from="annual_income",
    ),
    FieldSpec(
        "social_category",
        FieldType.ENUM,
        "Which social category do you belong to?",
        "Reserved category of the applicant.",
        values=("general", "obc", "sc", "st"),
        cues=("scheduled caste", "scheduled tribe", "sc", "st", "obc", "category"),
    ),
    FieldSpec(
        "occupation",
        FieldType.ENUM,
        "What is your main occupation?",
        "Primary occupation of the applicant.",
        values=(
            "farmer",
            "unorganised_worker",
            "street_vendor",
            "salaried",
            "self_employed",
            "student",
            "unemployed",
            "retired",
            "homemaker",
        ),
        cues=("farmer", "cultivat", "worker", "unorganised", "vendor", "hawker", "salaried", "student", "occupation"),
    ),
    FieldSpec(
        "land_holding_hectares",
        FieldType.FLOAT,
        "How much cultivable land does your family own (in hectares)?",
        "Cultivable land owned by the household in hectares.",
        unit="hectares",
        cues=("land", "hectare", "landholding", "cultivable"),
        buckets=(0, 1, 2, 5, 10**6),
    ),
    FieldSpec(
        "is_bpl",
        FieldType.BOOL,
        "Is your household listed as Below Poverty Line (BPL)?",
        "Household holds a BPL card or is listed in the BPL / deprivation list.",
        cues=("below poverty line", "bpl", "poverty", "deprivation"),
    ),
    FieldSpec(
        "disability_percent",
        FieldType.INT,
        "What is your certified disability percentage? (enter zero if none)",
        "Certified percentage of disability.",
        unit="percent",
        cues=("disability", "disabled", "divyang", "percent"),
        buckets=(0, 39, 79, 100),
    ),
    FieldSpec(
        "marital_status",
        FieldType.ENUM,
        "What is your marital status?",
        "Marital status.",
        values=("single", "married", "widowed", "divorced"),
        cues=("widow", "married", "marital", "husband"),
    ),
    FieldSpec(
        "is_pregnant",
        FieldType.BOOL,
        "Are you currently pregnant?",
        "Applicant is currently pregnant.",
        cues=("pregnant", "pregnancy", "maternity", "expectant"),
    ),
    FieldSpec(
        "num_children",
        FieldType.INT,
        "How many living children do you have?",
        "Number of living children.",
        cues=("child", "children", "birth", "first"),
        buckets=(0, 1, 2, 20),
    ),
    FieldSpec(
        "has_girl_child_under_10",
        FieldType.BOOL,
        "Do you have a daughter below 10 years of age?",
        "Parent or legal guardian of a girl child aged below 10 years.",
        cues=("girl child", "daughter"),
    ),
    FieldSpec(
        "is_income_taxpayer",
        FieldType.BOOL,
        "Did anyone in your household pay income tax last year?",
        "Applicant or household member paid income tax in the last assessment year.",
        cues=("income tax", "taxpayer", "income-tax"),
    ),
    FieldSpec(
        "is_govt_employee",
        FieldType.BOOL,
        "Are you a serving or retired government employee?",
        "Serving or retired employee of central/state government or a PSU.",
        cues=("government", "officer", "employee", "psu", "public sector"),
    ),
    FieldSpec(
        "is_epfo_member",
        FieldType.BOOL,
        "Are you a member of EPFO, ESIC or NPS?",
        "Covered under EPFO, ESIC or the National Pension System.",
        cues=("epfo", "esic", "nps", "provident fund"),
    ),
    FieldSpec(
        "has_bank_account",
        FieldType.BOOL,
        "Do you have a savings bank or post-office account?",
        "Holds a savings bank account or post office savings account.",
        cues=("bank account", "savings account", "post office"),
    ),
    FieldSpec(
        "has_pucca_house",
        FieldType.BOOL,
        "Does your family own a pucca (permanent) house?",
        "Household owns a pucca house anywhere in India.",
        cues=("pucca", "house", "dwelling", "kutcha"),
    ),
    FieldSpec(
        "has_lpg_connection",
        FieldType.BOOL,
        "Does your household already have an LPG connection?",
        "Household already holds an LPG connection.",
        cues=("lpg", "gas connection"),
    ),
    FieldSpec(
        "education_level",
        FieldType.ENUM,
        "What is your current education status?",
        "Highest education level or current enrolment.",
        values=("none", "school", "post_matric", "graduate"),
        cues=("matric", "class", "study", "studying", "course", "student", "education"),
    ),
    FieldSpec(
        "is_starting_new_enterprise",
        FieldType.BOOL,
        "Are you planning to set up a new (greenfield) enterprise?",
        "Applicant intends to set up a new enterprise in manufacturing, services, trading or agri-allied activity.",
        cues=("enterprise", "greenfield", "business", "entrepreneur"),
    ),
    FieldSpec(
        "state",
        FieldType.ENUM,
        "Which state or union territory do you live in?",
        "State or union territory of residence.",
        values=STATES,
        cues=("resident", "state", "west bengal", "domicile"),
        since=2,
    ),
    FieldSpec(
        "school_class",
        FieldType.INT,
        "Which class are you studying in? (enter 13 for college or vocational study, zero if not studying)",
        "Class of current enrolment; 13 stands for college or vocational study and 0 for not enrolled.",
        cues=("class", "enrolled", "studying", "student"),
        since=2,
    ),
    FieldSpec(
        "attends_govt_school",
        FieldType.BOOL,
        "Is the school run or aided by the government?",
        "Enrolled in a government-run or government-aided school or madrasah.",
        cues=("government-run", "government-aided", "madrasah", "school"),
        since=2,
    ),
    FieldSpec(
        "is_getting_married",
        FieldType.BOOL,
        "Do you have a marriage planned in the coming months?",
        "Applicant has a marriage fixed.",
        cues=("marriage", "wedding", "groom"),
        since=2,
    ),
    FieldSpec(
        "is_recorded_sharecropper",
        FieldType.BOOL,
        "Are you a recorded sharecropper (bhagchasi or bargadar)?",
        "Recorded as a sharecropper in the Record of Rights.",
        cues=("sharecropper", "bhagchasi", "bargadar"),
        since=2,
    ),
)

FIELD_MAP: dict[str, FieldSpec] = {f.name: f for f in FIELDS}
ASKABLE_FIELDS: tuple[str, ...] = tuple(f.name for f in FIELDS if not f.is_derived)
V1_FIELDS: tuple[FieldSpec, ...] = tuple(f for f in FIELDS if f.since == 1)


def coerce_value(field_name: str, value: Any) -> Any:
    """Coerce a raw user / LLM value into the ontology type, raising ValueError on mismatch."""
    spec = FIELD_MAP.get(field_name)
    if spec is None:
        raise ValueError(f"unknown field: {field_name}")
    if value is None:
        return None
    if spec.type is FieldType.BOOL:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in {"true", "yes", "y", "1"}:
            return True
        if isinstance(value, str) and value.strip().lower() in {"false", "no", "n", "0"}:
            return False
        if isinstance(value, int | float) and value in (0, 1):
            return bool(value)
        raise ValueError(f"{field_name}: expected boolean, got {value!r}")
    if spec.type is FieldType.INT:
        if isinstance(value, bool):
            raise ValueError(f"{field_name}: expected integer, got boolean")
        try:
            return int(float(str(value).replace(",", "")))
        except ValueError as exc:
            raise ValueError(f"{field_name}: expected integer, got {value!r}") from exc
    if spec.type is FieldType.FLOAT:
        if isinstance(value, bool):
            raise ValueError(f"{field_name}: expected number, got boolean")
        try:
            return float(str(value).replace(",", ""))
        except ValueError as exc:
            raise ValueError(f"{field_name}: expected number, got {value!r}") from exc
    sval = str(value).strip().lower()
    if sval not in spec.values:
        raise ValueError(f"{field_name}: {value!r} not in {list(spec.values)}")
    return sval


def normalise_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate a partial profile and add derived fields."""
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if value is None:
            continue
        spec = FIELD_MAP.get(key)
        if spec is None:
            raise ValueError(f"unknown field: {key}")
        if spec.is_derived:
            continue
        out[key] = coerce_value(key, value)
    if "annual_income" in out:
        out["monthly_income"] = int(out["annual_income"] // 12)
    return out


def ontology_json() -> list[dict[str, Any]]:
    return [
        {
            "name": f.name,
            "type": f.type.value,
            "description": f.description,
            "values": list(f.values),
            "unit": f.unit,
            "derived_from": f.derived_from,
            "question": f.question,
        }
        for f in FIELDS
    ]
