"""Guideline corpus: loading, section parsing and chunking."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from schemesetu.dsl import SchemeRules

DATA_DIR = Path(os.environ.get("SCHEMESETU_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
CORPORA = {
    "dev": (DATA_DIR / "guidelines", DATA_DIR / "rules" / "gold"),
    "heldout": (DATA_DIR / "guidelines_heldout", DATA_DIR / "rules" / "gold_heldout"),
    # The live catalogue, written from current official sources. "dev" and "heldout" are the frozen v1 benchmark.
    "catalog": (DATA_DIR / "catalog" / "guidelines", DATA_DIR / "catalog" / "rules"),
}
CATALOG_DIR = DATA_DIR / "catalog" / "schemes"
GUIDELINE_DIR, GOLD_DIR = CORPORA["dev"]

_EXCLUSION_KEYS = ("exclu", "ineligib", "not covered", "who cannot", "not eligible")
_ELIGIBILITY_KEYS = ("eligib", "who can", "criteria", "qualif")
_BENEFIT_KEYS = ("benefit", "at a glance")


def section_role(heading: str) -> str:
    """Classify a section heading as eligibility, exclusion, benefit or other."""
    h = heading.lower()
    if any(k in h for k in _EXCLUSION_KEYS):
        return "exclusion"
    if any(k in h for k in _ELIGIBILITY_KEYS):
        return "eligibility"
    if any(k in h for k in _BENEFIT_KEYS):
        return "benefit"
    return "other"


_HEADING = re.compile(r"^##\s+(\d+)\.\s+(.*)$")
_CLAUSE = re.compile(r"^(\d+\.\d+)\s+(.*)$")


@dataclass
class Clause:
    section: str
    heading: str
    text: str


@dataclass
class Guideline:
    scheme_id: str
    title: str
    ministry: str
    category: str
    raw: str
    clauses: list[Clause] = field(default_factory=list)

    def section_text(self, section: str) -> str:
        """Text of a clause ('3.2') or of a whole top-level section ('3')."""
        if "." in section:
            return " ".join(c.text for c in self.clauses if c.section == section)
        return " ".join(c.text for c in self.clauses if c.section.split(".")[0] == section)

    def clauses_by_role(self, role: str) -> list[Clause]:
        return [c for c in self.clauses if section_role(c.heading) == role]

    def rule_text(self) -> str:
        """Eligibility and exclusion clauses, formatted for prompting."""
        lines = []
        for c in self.clauses:
            if section_role(c.heading) in ("eligibility", "exclusion"):
                lines.append(f"[{c.section}] ({c.heading}) {c.text}")
        return "\n".join(lines)

    @property
    def short_name(self) -> str:
        return self.title.split(":")[0].strip()


def parse_guideline(scheme_id: str, raw: str) -> Guideline:
    lines = [ln.rstrip() for ln in raw.splitlines()]
    title = lines[0].lstrip("# ").strip() if lines else scheme_id
    meta: dict[str, str] = {}
    clauses: list[Clause] = []
    heading = ""
    for line in lines[1:]:
        if not line.strip():
            continue
        if m := _HEADING.match(line):
            heading = m.group(2).strip()
            continue
        if m := _CLAUSE.match(line):
            clauses.append(Clause(section=m.group(1), heading=heading, text=m.group(2).strip()))
            continue
        if ":" in line and not heading:
            key, _, val = line.partition(":")
            meta[key.strip().lower()] = val.strip()
        elif clauses:
            clauses[-1].text += " " + line.strip()
    return Guideline(
        scheme_id=scheme_id,
        title=title,
        ministry=meta.get("ministry", ""),
        category=meta.get("category", ""),
        raw=raw,
        clauses=clauses,
    )


@cache
def load_guideline(scheme_id: str, corpus: str = "dev") -> Guideline:
    path = CORPORA[corpus][0] / f"{scheme_id}.md"
    return parse_guideline(scheme_id, path.read_text(encoding="utf-8"))


def scheme_ids(corpus: str = "dev") -> list[str]:
    return sorted(p.stem for p in CORPORA[corpus][0].glob("*.md"))


def load_all_guidelines(corpus: str = "dev") -> dict[str, Guideline]:
    return {sid: load_guideline(sid, corpus) for sid in scheme_ids(corpus)}


def load_rules_dir(directory: Path) -> dict[str, SchemeRules]:
    rules: dict[str, SchemeRules] = {}
    for path in sorted(Path(directory).glob("*.json")):
        rules[path.stem] = SchemeRules.model_validate(json.loads(path.read_text(encoding="utf-8")))
    return rules


@cache
def load_gold_rules(corpus: str = "dev") -> dict[str, SchemeRules]:
    return load_rules_dir(CORPORA[corpus][1])


@dataclass
class Chunk:
    chunk_id: str
    scheme_id: str
    section: str
    heading: str
    text: str


def chunk_guideline(doc: Guideline) -> list[Chunk]:
    """One chunk per clause, prefixed with scheme title and heading for retrieval context."""
    return [
        Chunk(
            chunk_id=f"{doc.scheme_id}:{c.section}",
            scheme_id=doc.scheme_id,
            section=c.section,
            heading=c.heading,
            text=f"{doc.title}. {c.heading}. {c.text}",
        )
        for c in doc.clauses
    ]
