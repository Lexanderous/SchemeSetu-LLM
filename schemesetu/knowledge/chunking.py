"""Section-aware chunking.

A numbered clause is the unit people cite, so clauses are kept whole whenever they fit and are never merged with
clauses from another section. Prose without numbering is packed up to a target size at paragraph boundaries and
split at sentence boundaries only when a single paragraph is too long.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from schemesetu.corpus import Guideline, section_role
from schemesetu.knowledge.parsing import ParsedDocument

TARGET_WORDS = 160
MAX_WORDS = 240
_CLAUSE = re.compile(r"^(\d+(?:\.\d+)+|\d+(?=[.)]\s)|[A-Z](?=[.)]\s))[.)]?\s+")
_SENTENCE = re.compile(r"(?<=[.!?\u0964])\s+")


@dataclass
class ChunkDraft:
    text: str
    section: str = ""
    heading: str = ""
    role: str = "other"
    kind: str = "text"
    page: int | None = None
    context: str = ""

    @property
    def text_hash(self) -> str:
        return hashlib.sha256(re.sub(r"\W+", " ", self.text.lower()).strip().encode()).hexdigest()


def _split_long(text: str) -> list[str]:
    if len(text.split()) <= MAX_WORDS:
        return [text]
    parts: list[str] = []
    current: list[str] = []
    size = 0
    for sentence in _SENTENCE.split(text):
        words = sentence.split()
        while len(words) > MAX_WORDS:  # a table row or run-on line without punctuation
            parts.append(" ".join(words[:MAX_WORDS]))
            words = words[MAX_WORDS:]
        if size + len(words) > TARGET_WORDS and current:
            parts.append(" ".join(current))
            current, size = [], 0
        current.append(" ".join(words))
        size += len(words)
    if current:
        parts.append(" ".join(current))
    return [p for p in parts if p]


def chunk_document(doc: ParsedDocument, title: str | None = None) -> list[ChunkDraft]:
    title = title or doc.title
    drafts: list[ChunkDraft] = []
    heading = ""
    buffer: list[str] = []
    buffer_page: int | None = None

    def flush() -> None:
        nonlocal buffer, buffer_page
        if buffer:
            for part in _split_long(" ".join(buffer)):
                drafts.append(ChunkDraft(part, heading=heading, role=section_role(heading), page=buffer_page))
        buffer, buffer_page = [], None

    for block in doc.blocks:
        if block.kind == "heading":
            flush()
            heading = re.sub(r"^\d+(\.\d+)*[.)]?\s+", "", block.text)[:300]
            continue
        if block.kind == "table":
            flush()
            for part in _split_long(block.text):
                drafts.append(
                    ChunkDraft(part, heading=heading, role=section_role(heading), kind="table", page=block.page)
                )
            continue
        m = _CLAUSE.match(block.text)
        if m:
            flush()
            for part in _split_long(block.text[m.end() :]):
                drafts.append(
                    ChunkDraft(part, section=m.group(1), heading=heading, role=section_role(heading), page=block.page)
                )
            continue
        if buffer and sum(len(b.split()) for b in buffer) + len(block.text.split()) > TARGET_WORDS:
            flush()
        if not buffer:
            buffer_page = block.page
        buffer.append(block.text)
    flush()

    seen: set[str] = set()
    out = []
    for d in drafts:
        if len(d.text) < 12 or d.text_hash in seen:
            continue
        seen.add(d.text_hash)
        d.context = f"{title} > {d.heading}"[:400] if d.heading else title[:400]
        out.append(d)
    return out


def chunk_corpus_guideline(doc: Guideline, aliases: list[str] | None = None) -> list[ChunkDraft]:
    """The repository's own guideline summaries already have one clause per line.

    `aliases` (other names, including those in Indian languages) are added to the search context of the opening
    clause, so a scheme can be found by any name people use for it.
    """
    drafts = [
        ChunkDraft(
            c.text,
            section=c.section,
            heading=c.heading,
            role=section_role(c.heading),
            context=f"{doc.title} > {c.heading}"[:400],
        )
        for c in doc.clauses
    ]
    if drafts and aliases:
        drafts[0].context = f"{drafts[0].context} ({', '.join(aliases)})"[:400]
    return drafts
