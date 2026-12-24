"""Scheme catalogue: what each scheme is, where the facts come from, and who approved the latest change.

Entries are seeded from data/catalog and edited through revisions: someone proposes a change, a second person
publishes it. Publishing updates the entry, its eligibility rule and its knowledge-base source together, so the three
can never disagree.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import sessionmaker

from schemesetu.corpus import CATALOG_DIR, Guideline, load_gold_rules, parse_guideline
from schemesetu.db.models import RuleVersion, Scheme, SchemeRevision, User
from schemesetu.dsl import SchemeRules
from schemesetu.ontology import STATES

log = logging.getLogger(__name__)

CATEGORIES = (
    "agriculture", "disability", "education", "employment", "energy", "enterprise", "financial", "health",
    "housing", "insurance", "livelihood", "pension", "savings", "women",
)  # fmt: skip
DOCUMENT_KINDS: dict[str, str] = {
    "aadhaar": "Aadhaar card",
    "address_proof": "Proof of address",
    "age_proof": "Proof of age",
    "bank_passbook": "Bank or post office passbook",
    "bank_statement": "Bank statement",
    "birth_certificate": "Birth certificate",
    "birth_certificate_child": "Birth certificate of the child",
    "caste_certificate": "Caste certificate",
    "death_certificate_spouse": "Death certificate of the husband",
    "disability_certificate": "Disability certificate",
    "enrolment_certificate": "School or college enrolment certificate",
    "groom_age_proof": "Proof of age of the groom",
    "income_certificate": "Income certificate",
    "job_card": "Rural employment job card",
    "land_record": "Land record (Record of Rights)",
    "marksheet": "Mark sheet of the last examination",
    "marriage_proof": "Proof of the planned marriage",
    "mobile_number": "Mobile number linked to Aadhaar",
    "no_house_declaration": "Declaration that no pucca house is owned",
    "photo": "Passport-size photographs",
    "pregnancy_record": "Mother and child protection card",
    "project_report": "Project report",
    "ration_card": "Ration card or BPL proof",
    "unmarried_declaration": "Declaration of unmarried status",
    "vending_certificate": "Certificate of vending or vendor identity card",
    "voter_id": "Voter identity card",
}


def _https(value: str | None) -> str | None:
    if value is not None and not value.startswith("https://"):
        raise ValueError("links must start with https://")
    return value


Url = Annotated[str, AfterValidator(_https), Field(max_length=600)]
Line = Annotated[str, Field(min_length=3, max_length=600)]


class SourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=3, max_length=300)]
    url: Url
    publisher: Annotated[str, Field(min_length=2, max_length=200)]
    published_on: date | None = None
    checked: Literal["full", "extract", "unchecked"] = "unchecked"


class SchemeEntry(BaseModel):
    """Everything the catalogue knows about a scheme, apart from the executable rule."""

    model_config = ConfigDict(extra="forbid")

    scheme_id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")]
    name: Annotated[str, Field(min_length=3, max_length=200)]
    level: Literal["central", "state"]
    state: str | None = None
    status: Literal["active", "superseded", "inactive"] = "active"
    superseded_by: str | None = None
    status_note: Annotated[str, Field(max_length=600)] | None = None
    added_on: date
    launched_on: date | None = None
    last_verified_on: date | None = None
    needs_human_check: bool = True
    department: Annotated[str, Field(min_length=3, max_length=200)]
    categories: Annotated[list[Literal[CATEGORIES]], Field(min_length=1)]
    summary: Line
    benefits: Annotated[list[Line], Field(min_length=1, max_length=12)]
    eligibility: Annotated[list[Line], Field(max_length=20)] = []
    exclusions: Annotated[list[Line], Field(max_length=20)] = []
    cautions: Annotated[list[Line], Field(max_length=12)] = []
    documents: Annotated[list[Literal[tuple(DOCUMENT_KINDS)]], Field(max_length=20)] = []
    steps: Annotated[list[Line], Field(max_length=12)] = []
    portal: Url | None = None
    apply_url: Url | None = None
    sources: Annotated[list[SourceRef], Field(min_length=1, max_length=12)]
    aliases: Annotated[list[Annotated[str, Field(min_length=2, max_length=80)]], Field(max_length=30)] = []

    @model_validator(mode="after")
    def _consistent(self) -> SchemeEntry:
        if (self.level == "state") != (self.state is not None):
            raise ValueError("a state scheme needs a state, and a central scheme must not have one")
        if self.state is not None and self.state not in STATES:
            raise ValueError(f"unknown state {self.state!r}")
        if self.status == "active" and not self.eligibility:
            raise ValueError("an active scheme needs at least one eligibility clause")
        return self


class RevisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry: SchemeEntry
    rule: dict[str, Any] | None = None
    notes: Annotated[str, Field(max_length=2000)] | None = None


def guideline_markdown(s: dict[str, Any]) -> str:
    """Render the numbered summary the rules quote from."""
    lines = [f"# {s['name']}", f"Ministry: {s['department']}", f"Category: {s['categories'][0]}", ""]
    n = 0

    def section(heading: str, items: list[str], number: int) -> None:
        if items:
            lines.append(f"## {number}. {heading}")
            lines.extend(f"{number}.{i} {text}" for i, text in enumerate(items, start=1))
            lines.append("")

    section("About", [s["summary"], *([s["status_note"]] if s.get("status_note") else [])], n + 1)
    section("Benefits", s["benefits"], n + 2)
    section("Eligibility", s["eligibility"], n + 3)
    section("Exclusions", s["exclusions"], n + 4)
    section("Check before applying", s["cautions"], n + 5)
    section("How to apply", s["steps"], n + 6)
    section("Documents needed", [DOCUMENT_KINDS[d] for d in s["documents"]], n + 7)
    return "\n".join(lines)


def as_guideline(entry: dict[str, Any]) -> Guideline:
    return parse_guideline(entry["scheme_id"], guideline_markdown(entry))


def load_seed_entries() -> dict[str, dict[str, Any]]:
    entries = {}
    for path in sorted(CATALOG_DIR.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries[path.stem] = SchemeEntry.model_validate(raw).model_dump(mode="json")
    return entries


def _fingerprint(entry: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:16]


class CatalogError(ValueError):
    pass


class Catalog:
    def __init__(self, session: sessionmaker) -> None:
        self.Session = session

    # ---- seeding -------------------------------------------------------------------------------------
    def seed(self) -> None:
        """Load the shipped catalogue. Entries and rules that someone has edited here are never overwritten."""
        entries, rules = load_seed_entries(), load_gold_rules("catalog")
        with self.Session.begin() as s:
            edited = set(s.scalars(select(SchemeRevision.scheme_id).where(SchemeRevision.status == "published")))
            for sid, entry in entries.items():
                if sid in edited:
                    continue
                payload = {**entry, "seed": _fingerprint(entry)}
                row = s.get(Scheme, sid)
                if row is None:
                    s.add(self._row(payload, 1))
                elif row.payload.get("seed") != payload["seed"]:
                    self._apply(row, payload)
                self._seed_rule(s, sid, rules.get(sid))

    @staticmethod
    def _seed_rule(s: Any, sid: str, rules: SchemeRules | None) -> None:
        current = s.scalar(select(RuleVersion).where(RuleVersion.scheme_id == sid, RuleVersion.status == "approved"))
        if current is not None and current.source not in ("gold", "catalog"):
            return  # approved by a reviewer on this server
        if current is not None and rules is not None and current.digest == rules.digest():
            return
        if current is not None:
            current.status = "superseded"
        if rules is not None:
            s.add(
                RuleVersion(
                    scheme_id=sid,
                    digest=rules.digest(),
                    status="approved",
                    source="catalog",
                    payload=rules.model_dump(mode="json"),
                    min_confidence=1.0,
                    review_notes="shipped with the catalogue; every condition quotes a numbered clause",
                )
            )

    @staticmethod
    def _row(payload: dict[str, Any], revision: int) -> Scheme:
        row = Scheme(scheme_id=payload["scheme_id"], revision=revision)
        Catalog._apply(row, payload, bump=False)
        return row

    @staticmethod
    def _apply(row: Scheme, payload: dict[str, Any], bump: bool = True) -> None:
        verified = payload.get("last_verified_on")
        row.name, row.level, row.state = payload["name"], payload["level"], payload["state"]
        row.status, row.payload = payload["status"], payload
        row.added_on = date.fromisoformat(payload["added_on"])
        row.last_verified_on = date.fromisoformat(verified) if verified else None
        if bump:
            row.revision += 1

    # ---- reading -------------------------------------------------------------------------------------
    def entries(self) -> dict[str, dict[str, Any]]:
        with self.Session() as s:
            return {
                r.scheme_id: {**{k: v for k, v in r.payload.items() if k != "seed"}, "revision": r.revision}
                for r in s.scalars(select(Scheme).order_by(Scheme.scheme_id))
            }

    def revisions(self, status: str | None = None, scheme_id: str | None = None) -> list[dict[str, Any]]:
        with self.Session() as s:
            q = select(SchemeRevision).order_by(SchemeRevision.id.desc()).limit(200)
            if status:
                q = q.where(SchemeRevision.status == status)
            if scheme_id:
                q = q.where(SchemeRevision.scheme_id == scheme_id)
            return [
                {
                    "id": r.id,
                    "scheme_id": r.scheme_id,
                    "status": r.status,
                    "entry": r.payload["entry"],
                    "rule": r.payload.get("rule"),
                    "changes": r.payload.get("changes", []),
                    "notes": r.notes,
                    "author_id": r.author_id,
                    "reviewer_id": r.reviewer_id,
                    "created_at": r.created_at,
                    "reviewed_at": r.reviewed_at,
                }
                for r in s.scalars(q)
            ]

    # ---- editing -------------------------------------------------------------------------------------
    def propose(self, revision: RevisionIn, author_id: str | None) -> int:
        entry = revision.entry.model_dump(mode="json")
        sid = entry["scheme_id"]
        with self.Session.begin() as s:
            row = s.get(Scheme, sid)
            before = {k: v for k, v in row.payload.items() if k != "seed"} if row else {}
            changes = sorted(k for k in entry if entry[k] != before.get(k))
            if not changes and revision.rule is None:
                raise CatalogError("nothing has changed")
            criteria_changed = bool({"eligibility", "exclusions"} & set(changes))
            if entry["status"] == "active" and criteria_changed and revision.rule is None:
                raise CatalogError("the eligibility text changed, so the revision must include the matching rule")
            if entry["superseded_by"] and s.get(Scheme, entry["superseded_by"]) is None:
                raise CatalogError(f"superseded_by refers to an unknown scheme {entry['superseded_by']!r}")
            if revision.rule is not None:
                self._check_rule(entry, revision.rule)
            rev = SchemeRevision(
                scheme_id=sid,
                payload={"entry": entry, "rule": revision.rule, "changes": changes},
                author_id=author_id,
                notes=revision.notes,
            )
            s.add(rev)
            s.flush()
            return rev.id

    @staticmethod
    def _check_rule(entry: dict[str, Any], rule: dict[str, Any]) -> SchemeRules:
        try:
            rules = SchemeRules(scheme_id=entry["scheme_id"], rule=rule, extracted_by="catalog-editor")
        except ValidationError as exc:
            raise CatalogError(f"the rule is not valid: {exc.errors()[0]['msg']}") from exc
        doc = as_guideline(entry)
        for c in rules.conditions():
            if c.citation.quote not in doc.section_text(c.citation.section):
                raise CatalogError(f"the rule quotes {c.citation.quote!r}, which is not in clause {c.citation.section}")
        return rules

    def review(self, revision_id: int, publish: bool, reviewer_id: str | None, notes: str | None) -> dict[str, Any]:
        with self.Session.begin() as s:
            rev = s.get(SchemeRevision, revision_id)
            if rev is None:
                raise KeyError(revision_id)
            if rev.status != "in_review":
                raise CatalogError(f"revision {revision_id} is already {rev.status}")
            if publish and reviewer_id is not None and rev.author_id == reviewer_id:
                editors = s.scalar(
                    select(func.count())
                    .select_from(User)
                    .where(User.role.in_(("admin", "reviewer")), User.disabled.is_(False))
                )
                if editors > 1:
                    raise CatalogError("someone other than the author must publish this revision")
            rev.reviewer_id, rev.reviewed_at = reviewer_id, datetime.now(UTC)
            if notes:
                rev.notes = f"{rev.notes}\n\nReview: {notes}" if rev.notes else f"Review: {notes}"
            if not publish:
                rev.status = "rejected"
                return {"id": rev.id, "scheme_id": rev.scheme_id, "status": rev.status}
            entry, rule = rev.payload["entry"], rev.payload.get("rule")
            row = s.get(Scheme, rev.scheme_id)
            if row is None:
                s.add(self._row(entry, 1))
            else:
                self._apply(row, entry)
            if rule is not None or entry["status"] != "active":
                s.execute(
                    update(RuleVersion)
                    .where(RuleVersion.scheme_id == rev.scheme_id, RuleVersion.status == "approved")
                    .values(status="superseded")
                )
            if rule is not None and entry["status"] == "active":
                rules = self._check_rule(entry, rule)
                s.add(
                    RuleVersion(
                        scheme_id=rev.scheme_id,
                        digest=rules.digest(),
                        status="approved",
                        source="catalog-editor",
                        payload=rules.model_dump(mode="json"),
                        min_confidence=1.0,
                        review_notes=f"published with catalogue revision {rev.id}",
                        reviewed_at=datetime.now(UTC),
                    )
                )
            rev.status = "published"
            return {"id": rev.id, "scheme_id": rev.scheme_id, "status": rev.status}
