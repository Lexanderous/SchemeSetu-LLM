"""Conversational assistant."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from schemesetu.api.deps import CurrentUser, get_service, rate_limit

router = APIRouter(prefix="/api/v1/conversations", tags=["assistant"])


class ConversationIn(BaseModel):
    scheme_id: Annotated[str, Field(max_length=64)] | None = None


class QuestionIn(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    language: Literal["en", "hi", "bn", "ta", "te"] = "en"


@router.post("")
def create(request: Request, user: CurrentUser, body: ConversationIn):
    service = get_service(request)
    if body.scheme_id is not None and body.scheme_id not in service.entries:
        raise HTTPException(404, "unknown scheme")
    return {"id": service.assistant.create(user.id, body.scheme_id)}


@router.get("")
def index(request: Request, user: CurrentUser):
    return get_service(request).assistant.list(user.id)


@router.get("/{cid}")
def show(request: Request, user: CurrentUser, cid: str):
    try:
        return get_service(request).assistant.get(user.id, cid)
    except KeyError as exc:
        raise HTTPException(404, "unknown conversation") from exc


@router.delete("/{cid}")
def remove(request: Request, user: CurrentUser, cid: str):
    try:
        get_service(request).assistant.delete(user.id, cid)
    except KeyError as exc:
        raise HTTPException(404, "unknown conversation") from exc
    return {"deleted": True}


@router.post("/{cid}/messages", dependencies=[Depends(rate_limit("ask", 30, 60))])
def ask(request: Request, user: CurrentUser, cid: str, body: QuestionIn):
    """Ask a question. Sends server-sent events when the client accepts them, otherwise one JSON reply."""
    service = get_service(request)
    try:
        service.assistant.get(user.id, cid)
    except KeyError as exc:
        raise HTTPException(404, "unknown conversation") from exc
    facts, _ = service.accounts.profile(user.id)
    events = service.assistant.ask(
        user.id,
        cid,
        body.text.strip(),
        language=body.language,
        state=facts.get("state"),
        verdicts=service.chat_verdicts(user.id),
    )

    def tracked() -> Iterator[dict[str, Any]]:
        for event in events:
            if event["event"] == "final":
                m = event["meta"]
                service.analytics.record(
                    "answer", value=m["technical"]["total_ms"], supported=m["supported"], provenance=m["provenance"]
                )
            yield event

    if "text/event-stream" not in request.headers.get("accept", ""):
        return list(tracked())[-1]

    def stream() -> Iterator[str]:
        for event in tracked():
            yield f"event: {event['event']}\ndata: {json.dumps(event, default=str)}\n\n"

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)
