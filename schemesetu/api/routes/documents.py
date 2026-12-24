"""Document centre."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from schemesetu.api.deps import CurrentUser, get_service, rate_limit
from schemesetu.documents.service import DocumentError
from schemesetu.ontology import FIELD_MAP

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


class ConfirmIn(BaseModel):
    doc_type: Annotated[str, Field(max_length=40)]
    fields: Annotated[dict[str, Any], Field(max_length=20)]
    update_profile: list[Annotated[str, Field(max_length=40)]] = []


@router.get("")
def index(request: Request, user: CurrentUser):
    return get_service(request).documents.list(user.id)


@router.post("", dependencies=[Depends(rate_limit("upload", 30, 600))])
def upload(
    request: Request,
    user: CurrentUser,
    file: Annotated[UploadFile, File()],
    doc_type: Annotated[str | None, Form()] = None,
):
    service = get_service(request)
    limit = service.settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)  # never read more than the limit, whatever the client claims
    try:
        doc_id = service.documents.upload(user.id, file.filename or "document", data, doc_type or None)
    except DocumentError as exc:
        raise HTTPException(422, str(exc)) from exc
    service.analytics.record("document_uploaded")
    return service.documents.get(user.id, doc_id)


@router.get("/{doc_id}")
def show(request: Request, user: CurrentUser, doc_id: str):
    try:
        return get_service(request).documents.get(user.id, doc_id)
    except KeyError as exc:
        raise HTTPException(404, "unknown document") from exc


@router.get("/{doc_id}/preview")
def preview(request: Request, user: CurrentUser, doc_id: str):
    try:
        png = get_service(request).documents.preview(user.id, doc_id)
    except KeyError as exc:
        raise HTTPException(404, "unknown document") from exc
    except DocumentError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("/{doc_id}/confirm")
def confirm(request: Request, user: CurrentUser, doc_id: str, body: ConfirmIn):
    """Accept the values the person checked. Only fields named in `update_profile` reach the eligibility profile."""
    service = get_service(request)
    try:
        out = service.documents.confirm(user.id, doc_id, body.doc_type, body.fields)
    except KeyError as exc:
        raise HTTPException(404, "unknown document") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    chosen = {k: v for k, v in out["facts"].items() if k in body.update_profile and k in FIELD_MAP}
    if chosen:
        service.accounts.update_profile(user.id, chosen, "document", reference=doc_id)
    ticked = service.tracker.attach_document(user.id, body.doc_type, doc_id)
    if out["expires_on"]:
        due = date.fromisoformat(out["expires_on"]) - timedelta(days=30)
        if due > date.today():
            name = service.documents.get(user.id, doc_id)["file_name"]
            service.tracker.add_reminder(user.id, f"Renew before it expires: {name}", due, None)
    service.analytics.record("document_confirmed", value=len(out["corrected"]), extracted=out["extracted"])
    return {**out, "profile_updated": sorted(chosen), "checklists_updated": ticked}


@router.delete("/{doc_id}")
def remove(request: Request, user: CurrentUser, doc_id: str):
    try:
        get_service(request).documents.delete(user.id, doc_id)
    except KeyError as exc:
        raise HTTPException(404, "unknown document") from exc
    return {"deleted": True}
