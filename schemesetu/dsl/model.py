from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from schemesetu.ontology import FIELD_MAP, FieldType, coerce_value


class Op(str, Enum):
    EQ = "eq"
    NEQ = "neq"
    LT = "lt"
    LTE = "lte"
    GT = "gt"
    GTE = "gte"
    IN = "in"
    NOT_IN = "not_in"


NUMERIC_OPS = {Op.LT, Op.LTE, Op.GT, Op.GTE}
SET_OPS = {Op.IN, Op.NOT_IN}

OP_TEXT = {
    Op.EQ: "is",
    Op.NEQ: "is not",
    Op.LT: "is below",
    Op.LTE: "is at most",
    Op.GT: "is above",
    Op.GTE: "is at least",
    Op.IN: "is one of",
    Op.NOT_IN: "is not one of",
}


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section: str = Field(description="Section number in the guideline document, e.g. '3.2'.")
    quote: str = Field(description="Verbatim span copied from the guideline that supports this condition.")


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["condition"] = "condition"
    field: str
    op: Op
    value: Any
    citation: Citation

    @field_validator("field")
    @classmethod
    def _known_field(cls, v: str) -> str:
        if v not in FIELD_MAP:
            raise ValueError(f"unknown ontology field '{v}'")
        return v

    @model_validator(mode="after")
    def _type_check(self) -> Condition:
        spec = FIELD_MAP[self.field]
        if self.op in NUMERIC_OPS and spec.type not in (FieldType.INT, FieldType.FLOAT):
            raise ValueError(f"operator {self.op.value} needs a numeric field, '{self.field}' is {spec.type.value}")
        if self.op in SET_OPS:
            if not isinstance(self.value, list) or not self.value:
                raise ValueError(f"operator {self.op.value} needs a non-empty list value")
            self.value = sorted({coerce_value(self.field, v) for v in self.value}, key=str)
        else:
            self.value = coerce_value(self.field, self.value)
        return self

    def key(self) -> tuple[str, str, str]:
        """Canonical identity used for clause-level matching in evaluation."""
        return (self.field, self.op.value, json.dumps(self.value, sort_keys=True))

    def describe(self) -> str:
        spec = FIELD_MAP[self.field]
        val = self.value
        if isinstance(val, list):
            val = ", ".join(str(v) for v in val)
        elif isinstance(val, bool):
            return f"{self.field.replace('_', ' ')} is {'yes' if val else 'no'}"
        unit = f" {spec.unit}" if spec.unit and spec.type is not FieldType.ENUM else ""
        return f"{self.field.replace('_', ' ')} {OP_TEXT[self.op]} {val}{unit}"


class AllNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["all"] = "all"
    children: list[RuleNode] = Field(min_length=1)


class AnyNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["any"] = "any"
    children: list[RuleNode] = Field(min_length=1)


class NotNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["not"] = "not"
    child: RuleNode


RuleNode = Annotated[Condition | AllNode | AnyNode | NotNode, Field(discriminator="type")]

AllNode.model_rebuild()
AnyNode.model_rebuild()
NotNode.model_rebuild()


class SchemeRules(BaseModel):
    """A compiled, versioned rule set for one scheme."""

    model_config = ConfigDict(extra="forbid")

    scheme_id: str
    rule: RuleNode
    extracted_by: str = "gold"
    notes: str | None = None

    def digest(self) -> str:
        payload = json.dumps(self.rule.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(f"{self.scheme_id}|{payload}".encode()).hexdigest()[:16]

    def conditions(self) -> list[Condition]:
        return list(iter_conditions(self.rule))

    def fields(self) -> set[str]:
        return {c.field for c in self.conditions()}


def iter_conditions(node: Any) -> Iterator[Condition]:
    if isinstance(node, Condition):
        yield node
    elif isinstance(node, AllNode | AnyNode):
        for child in node.children:
            yield from iter_conditions(child)
    elif isinstance(node, NotNode):
        yield from iter_conditions(node.child)


def signed_conditions(node: Any, negated: bool = False) -> Iterator[tuple[Condition, bool]]:
    """Yield conditions together with whether they sit under an odd number of NOT nodes."""
    if isinstance(node, Condition):
        yield node, negated
    elif isinstance(node, AllNode | AnyNode):
        for child in node.children:
            yield from signed_conditions(child, negated)
    elif isinstance(node, NotNode):
        yield from signed_conditions(node.child, not negated)


def rule_json_schema() -> dict[str, Any]:
    """JSON schema handed to the LLM for constrained decoding of a rule set."""
    return SchemeRules.model_json_schema()
