"""Application tracker and reminders."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from schemesetu.api.deps import CurrentUser, get_service
from schemesetu.tracker import TrackerError

router = APIRouter(prefix="/api/v1", tags=["applications"])
Note = Annotated[str, Field(min_length=1, max_length=1000)]


class ApplicationIn(BaseModel):
    scheme_id: Annotated[str, Field(max_length=64)]


class StatusIn(BaseModel):
    status: Annotated[str, Field(max_length=24)]
    note: Note | None = None
    reference: Annotated[str, Field(max_length=80)] | None = None


class NoteIn(BaseModel):
    note: Note


class ItemIn(BaseModel):
    done: bool


class ReminderIn(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    due_on: date
    application_id: str | None = None


def _missing(exc: KeyError, what: str) -> HTTPException:
    return HTTPException(404, f"unknown {what}")


@router.get("/applications")
def index(request: Request, user: CurrentUser):
    return get_service(request).tracker.list(user.id)


@router.post("/applications")
def create(request: Request, user: CurrentUser, body: ApplicationIn):
    service = get_service(request)
    entry = service.entries.get(body.scheme_id)
    if entry is None or entry["status"] != "active":
        raise HTTPException(404, "this scheme is not open")
    app_id, created = service.tracker.create(user.id, entry)
    if created:
        service.analytics.record("application_started", scheme_id=body.scheme_id)
    return {**service.tracker.get(user.id, app_id), "created": created}


@router.get("/applications/{app_id}")
def show(request: Request, user: CurrentUser, app_id: str):
    try:
        return get_service(request).tracker.get(user.id, app_id)
    except KeyError as exc:
        raise _missing(exc, "application") from exc


@router.patch("/applications/{app_id}")
def set_status(request: Request, user: CurrentUser, app_id: str, body: StatusIn):
    tracker = get_service(request).tracker
    try:
        tracker.set_status(user.id, app_id, body.status, body.note, body.reference)
        return tracker.get(user.id, app_id)
    except KeyError as exc:
        raise _missing(exc, "application") from exc
    except TrackerError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/applications/{app_id}/notes")
def add_note(request: Request, user: CurrentUser, app_id: str, body: NoteIn):
    tracker = get_service(request).tracker
    try:
        tracker.add_note(user.id, app_id, body.note.strip())
        return tracker.get(user.id, app_id)
    except KeyError as exc:
        raise _missing(exc, "application") from exc


@router.patch("/applications/{app_id}/checklist/{item_id}")
def check(request: Request, user: CurrentUser, app_id: str, item_id: int, body: ItemIn):
    tracker = get_service(request).tracker
    try:
        tracker.check_item(user.id, app_id, item_id, body.done)
        return tracker.get(user.id, app_id)
    except KeyError as exc:
        raise _missing(exc, "application") from exc


@router.delete("/applications/{app_id}")
def remove(request: Request, user: CurrentUser, app_id: str):
    try:
        get_service(request).tracker.delete(user.id, app_id)
    except KeyError as exc:
        raise _missing(exc, "application") from exc
    return {"deleted": True}


@router.get("/reminders")
def reminders(request: Request, user: CurrentUser):
    return get_service(request).tracker.reminders(user.id)


@router.post("/reminders")
def add_reminder(request: Request, user: CurrentUser, body: ReminderIn):
    try:
        rid = get_service(request).tracker.add_reminder(user.id, body.title.strip(), body.due_on, body.application_id)
    except KeyError as exc:
        raise _missing(exc, "application") from exc
    return {"id": rid}


@router.patch("/reminders/{reminder_id}")
def update_reminder(request: Request, user: CurrentUser, reminder_id: int, body: ItemIn):
    try:
        get_service(request).tracker.update_reminder(user.id, reminder_id, body.done)
    except KeyError as exc:
        raise _missing(exc, "reminder") from exc
    return {"ok": True}


@router.delete("/reminders/{reminder_id}")
def delete_reminder(request: Request, user: CurrentUser, reminder_id: int):
    try:
        get_service(request).tracker.update_reminder(user.id, reminder_id, None, remove=True)
    except KeyError as exc:
        raise _missing(exc, "reminder") from exc
    return {"deleted": True}
