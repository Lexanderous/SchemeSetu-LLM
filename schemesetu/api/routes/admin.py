"""Administration: catalogue workflow, knowledge base, retrieval lab, benchmarks, users and monitoring."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from schemesetu.accounts import AccountError
from schemesetu.api.deps import AdminUser, ReviewerUser, client_pseudonym, get_service
from schemesetu.assistant.guard import looks_like_injection
from schemesetu.catalog import CatalogError, RevisionIn, SchemeEntry, as_guideline
from schemesetu.corpus import DATA_DIR
from schemesetu.knowledge.chunking import chunk_document
from schemesetu.knowledge.fetch import FetchError, fetch
from schemesetu.knowledge.parsing import ParseError, parse
from schemesetu.knowledge.retrieval import Filters, RetrievalConfig
from schemesetu.ontology import STATES

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
REPORTS = DATA_DIR.parent / "reports"


class ReviewIn(BaseModel):
    action: Literal["publish", "reject"]
    notes: Annotated[str, Field(max_length=2000)] | None = None


class DraftRuleIn(BaseModel):
    entry: SchemeEntry
    extractor: Literal["pattern", "llm"] = "pattern"


class SourceMeta(BaseModel):
    title: Annotated[str, Field(max_length=300)] = ""
    scheme_id: Annotated[str, Field(max_length=64)] | None = None
    publisher: Annotated[str, Field(max_length=200)] = ""
    url: Annotated[str, Field(max_length=600)] | None = None
    state: str | None = None
    published_on: date | None = None


class SourceStatus(BaseModel):
    status: Literal["current", "outdated", "draft"]
    reliability: Literal["official", "summary", "unverified"] | None = None


class RetrievalTest(BaseModel):
    query: Annotated[str, Field(min_length=1, max_length=400)]
    scheme_id: str | None = None
    state: str | None = None
    include_drafts: bool = False
    dense: bool = True
    sparse: bool = True
    expand: bool = True
    rerank: bool = True
    k: Annotated[int, Field(ge=1, le=20)] = 8


class RoleIn(BaseModel):
    role: Annotated[str, Field(max_length=16)]


def _log(request: Request, user: Any, action: str, target: str | None = None) -> None:
    get_service(request).accounts.record_security_event(
        action, actor=user.id if user else "api-key", target=target, client=client_pseudonym(request)
    )


# ---- overview ------------------------------------------------------------------------------------------------
@router.get("/overview")
def overview(request: Request, user: ReviewerUser, days: int = 30):
    from schemesetu.analytics import Analytics

    service = get_service(request)
    out = service.analytics.admin(min(max(days, 1), 365))
    if user is not None and user.role != "admin":
        out["errors"] = []
    return {
        **out,
        "users": service.accounts.counts(),
        "catalogue": Analytics.catalogue(service.entries),
        "revisions_waiting": len(service.catalog.revisions("in_review")),
        "rules_waiting": len(service.repo.rule_versions(status="pending_review")),
        "system": {
            "database": service.repo.engine.dialect.name,
            "embedder": service.kb.embedder.name,
            "reranker": service.settings.reranker,
            "llm": service.llm.name if service.llm else None,
            "ocr": service.documents.ocr.name if service.documents.ocr else None,
            "demo": service.settings.demo,
        },
    }


@router.get("/security-events")
def security_events(request: Request, _user: AdminUser):
    return [
        {"id": e.id, "action": e.action, "actor": e.actor, "target": e.target, "client": e.client, "at": e.created_at}
        for e in get_service(request).accounts.security_events()
    ]


@router.get("/users")
def users(request: Request, _user: AdminUser):
    return [
        {"id": u.id, "email": u.email, "name": u.display_name, "role": u.role, "created_at": u.created_at}
        for u in get_service(request).accounts.list_users()
    ]


@router.patch("/users/{user_id}")
def set_role(request: Request, user: AdminUser, user_id: str, body: RoleIn):
    if user is None:
        raise HTTPException(403, "sign in with an administrator account to change roles")
    try:
        changed = get_service(request).accounts.set_role(user, user_id, body.role)
    except KeyError as exc:
        raise HTTPException(404, "unknown user") from exc
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
    _log(request, user, "role_changed", f"{user_id}:{body.role}")
    return {"id": changed.id, "role": changed.role}


# ---- catalogue workflow --------------------------------------------------------------------------------------
@router.get("/schemes/{scheme_id}")
def editable(request: Request, _user: ReviewerUser, scheme_id: str):
    """Entry and rule in the shape a revision expects."""
    service = get_service(request)
    entry = service.entries.get(scheme_id)
    if entry is None:
        raise HTTPException(404, "unknown scheme")
    rules = service.rules.get(scheme_id)
    return {
        "entry": {k: v for k, v in entry.items() if k != "revision"},
        "rule": rules.model_dump(mode="json")["rule"] if rules else None,
        "revision": entry["revision"],
        "history": service.catalog.revisions(scheme_id=scheme_id),
    }


@router.get("/revisions")
def revisions(request: Request, _user: ReviewerUser, status: str | None = None):
    return get_service(request).catalog.revisions(status)


@router.post("/revisions")
def propose(request: Request, user: ReviewerUser, body: RevisionIn):
    try:
        rid = get_service(request).catalog.propose(body, user.id if user else None)
    except CatalogError as exc:
        raise HTTPException(422, str(exc)) from exc
    _log(request, user, "revision_proposed", body.entry.scheme_id)
    return {"id": rid, "status": "in_review"}


@router.post("/revisions/{revision_id}")
def review(request: Request, user: ReviewerUser, revision_id: int, body: ReviewIn):
    service = get_service(request)
    try:
        out = service.catalog.review(revision_id, body.action == "publish", user.id if user else None, body.notes)
    except KeyError as exc:
        raise HTTPException(404, "unknown revision") from exc
    except CatalogError as exc:
        raise HTTPException(409, str(exc)) from exc
    if out["status"] == "published":
        service.reload_rules()
    _log(request, user, f"revision_{out['status']}", out["scheme_id"])
    return out


@router.post("/draft-rule")
def draft_rule(request: Request, _user: ReviewerUser, body: DraftRuleIn):
    """Compile an entry's eligibility text into a rule for the editor to check."""
    try:
        result = get_service(request).compile(body.extractor, as_guideline(body.entry.model_dump(mode="json")))
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {**result.to_json(), "rule": result.rules["rule"] if result.rules else None}


# ---- knowledge base ------------------------------------------------------------------------------------------
@router.get("/sources")
def sources(request: Request, _user: ReviewerUser):
    service = get_service(request)
    return {"sources": service.kb.sources(), "indexes": service.kb.indexes()}


def _ingest(request: Request, user: Any, data: bytes, meta: SourceMeta, file_name: str | None, source_type: str):
    service = get_service(request)
    if meta.scheme_id and meta.scheme_id not in service.entries:
        raise HTTPException(422, "unknown scheme")
    if meta.state and meta.state not in STATES:
        raise HTTPException(422, "unknown state")
    try:
        doc = parse(data, service.settings.max_pages, service.documents.ocr)
    except ParseError as exc:
        raise HTTPException(422, str(exc)) from exc
    title = meta.title.strip() or doc.title
    drafts = chunk_document(doc, title)
    if not drafts:
        raise HTTPException(422, "no usable text was found in this document")
    warnings = list(doc.warnings)
    suspicious = sum(looks_like_injection(d.text) for d in drafts)
    if suspicious:
        warnings.append(
            f"{suspicious} passage(s) contain text addressed to an AI system; they are never sent to the model"
        )
    slug = re.sub(r"[^a-z0-9]+", "-", (meta.url or title).lower()).strip("-")[:120]
    source, created = service.kb.add_source(
        {
            "key": f"{source_type}/{meta.scheme_id or 'general'}/{slug}"[:160],
            "scheme_id": meta.scheme_id,
            "title": title,
            "source_type": source_type,
            "publisher": meta.publisher,
            "url": meta.url,
            "level": "state" if meta.state else "central",
            "state": meta.state,
            "language": doc.language,
            "reliability": "unverified",
            "status": "draft",  # nothing is searchable by citizens until a reviewer has verified it
            "published_on": meta.published_on,
            "file_name": file_name,
            "parser": doc.parser,
            "pages": doc.pages,
        },
        drafts,
    )
    _log(request, user, "source_ingested", source.key)
    return {
        "id": source.id,
        "created": created,
        "version": source.version,
        "title": source.title,
        "language": source.language,
        "pages": doc.pages,
        "parser": doc.parser,
        "chunks": len(drafts),
        "warnings": warnings,
        "sample": [
            {"section": d.section, "heading": d.heading, "page": d.page, "kind": d.kind, "text": d.text[:300]}
            for d in drafts[:6]
        ],
    }


@router.post("/sources/upload")
def upload_source(
    request: Request, user: ReviewerUser, file: Annotated[UploadFile, File()], meta: Annotated[str, Form()] = "{}"
):
    try:
        parsed = SourceMeta.model_validate_json(meta)
    except ValueError as exc:
        raise HTTPException(422, "the source details are not valid") from exc
    limit = get_service(request).settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "the file is too large")
    kind = "pdf" if data[:5] == b"%PDF-" else "text"
    return _ingest(request, user, data, parsed, file.filename, kind)


@router.post("/sources/fetch")
def fetch_source(request: Request, user: ReviewerUser, body: SourceMeta):
    if get_service(request).settings.demo:
        raise HTTPException(400, "fetching pages needs a server; upload the file instead")
    if not body.url:
        raise HTTPException(422, "enter the address of the page")
    try:
        data, final = fetch(body.url)
    except FetchError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _ingest(request, user, data, body.model_copy(update={"url": final}), None, "web")


@router.patch("/sources/{source_id}")
def source_status(request: Request, user: ReviewerUser, source_id: int, body: SourceStatus):
    try:
        source = get_service(request).kb.set_status(source_id, body.status, body.reliability)
    except KeyError as exc:
        raise HTTPException(404, "unknown source") from exc
    _log(request, user, f"source_{body.status}", source.key)
    return {"id": source.id, "status": source.status, "reliability": source.reliability}


@router.delete("/sources/{source_id}")
def delete_source(request: Request, user: AdminUser, source_id: int):
    try:
        get_service(request).kb.delete_source(source_id)
    except KeyError as exc:
        raise HTTPException(404, "unknown source") from exc
    _log(request, user, "source_deleted", str(source_id))
    return {"deleted": True}


@router.post("/reindex")
def reindex(request: Request, user: AdminUser):
    job = get_service(request).jobs.submit("reindex", {})
    _log(request, user, "reindex")
    return {"job_id": job}


@router.post("/retrieval-test")
def retrieval_test(request: Request, _user: ReviewerUser, body: RetrievalTest):
    service = get_service(request)
    result = service.retriever.search(
        body.query,
        Filters(scheme_id=body.scheme_id, state=body.state, include_drafts=body.include_drafts),
        RetrievalConfig(dense=body.dense, sparse=body.sparse, expand=body.expand, rerank=body.rerank, k=body.k),
    )
    return {
        "supported": result.supported,
        "engine": result.engine,
        "timings_ms": result.timings_ms,
        "language": result.plan.language,
        "scheme_ids": result.plan.scheme_ids,
        "concepts": result.plan.concepts,
        "terms": result.plan.terms,
        "hits": [h.__dict__ for h in result.hits],
    }


# ---- benchmarks ----------------------------------------------------------------------------------------------
@router.get("/benchmarks")
def benchmarks(_user: ReviewerUser):
    """Results written by the evaluation commands. A benchmark that has not been run is simply absent."""
    out: dict[str, Any] = {}
    for name in ("evaluation", "retrieval", "assistant", "eligibility", "ocr", "recommendation", "llm"):
        path = REPORTS / f"{name}.json"
        if path.exists():
            out[name] = json.loads(path.read_text(encoding="utf-8"))
    return out
