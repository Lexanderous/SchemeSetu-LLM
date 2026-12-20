from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ProfileIn(BaseModel):
    profile: dict[str, Any] = Field(
        default_factory=dict,
        examples=[{"age": 34, "gender": "female", "residence": "rural", "annual_income": 90000, "is_bpl": True}],
    )
    schemes: list[str] | None = Field(default=None, description="Restrict to these scheme ids.")
    explain_with_llm: bool = False


class SchemeVerdict(BaseModel):
    scheme_id: str
    scheme_name: str
    verdict: Literal["eligible", "not_eligible", "needs_more_info"]
    explanation: str
    missing_fields: list[str]
    failed_conditions: list[str]
    rule_digest: str
    certificate: dict[str, Any]
    trace: dict[str, Any] | None = None


class EligibilityOut(BaseModel):
    summary: dict[str, int]
    results: list[SchemeVerdict]


class AnswerIn(BaseModel):
    field: str
    value: Any


class Question(BaseModel):
    field: str
    text: str
    type: str
    values: list[str]
    unit: str | None
    expected_gain: float
    undecided_schemes: int


class InterviewState(BaseModel):
    session_id: str
    facts: dict[str, Any]
    asked: list[str]
    done: bool
    next_question: Question | None
    results: list[SchemeVerdict]


class CertificateIn(BaseModel):
    certificate: dict[str, Any]


class ExtractIn(BaseModel):
    scheme_id: str | None = Field(default=None, description="Compile an existing scheme's guideline.")
    corpus: Literal["dev", "heldout"] = "dev"
    title: str | None = Field(default=None, description="For a new guideline document (with text).")
    text: str | None = Field(default=None, description="Markdown guideline in the corpus format.")
    extractor: Literal["pattern", "llm"] = "pattern"


class ReviewIn(BaseModel):
    action: Literal["approve", "reject"]
    notes: str | None = None
