"""Sign-in, profile, recommendations, dashboard and privacy controls."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from schemesetu.accounts import AccountError, due_status
from schemesetu.analytics import Analytics
from schemesetu.api.deps import COOKIE, CurrentUser, OptionalUser, client_pseudonym, get_service, rate_limit
from schemesetu.db.models import User
from schemesetu.ontology import ASKABLE_FIELDS

router = APIRouter(prefix="/api/v1")
PROFILE_CORE = (
    "age", "gender", "state", "residence", "annual_income", "social_category", "occupation", "is_bpl",
    "marital_status", "is_income_taxpayer", "is_govt_employee", "has_bank_account", "has_pucca_house",
    "land_holding_hectares", "disability_percent",
)  # fmt: skip


class Credentials(BaseModel):
    email: Annotated[str, Field(max_length=254)]
    password: Annotated[str, Field(max_length=200)]


class Registration(Credentials):
    name: Annotated[str, Field(max_length=80)] = ""


class GuestIn(BaseModel):
    language: Annotated[str, Field(max_length=8)] = "en"


class UserPatch(BaseModel):
    name: Annotated[str, Field(max_length=80)] | None = None
    language: Annotated[str, Field(max_length=8)] | None = None


class FactsIn(BaseModel):
    facts: Annotated[dict[str, Any], Field(max_length=40)]
    source: Literal["user", "interview"] = "user"


def user_dict(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.display_name,
        "role": user.role,
        "is_guest": user.is_guest,
        "language": user.language,
        "created_at": user.created_at,
    }


def _set_cookie(request: Request, response: Response, token: str, days: int) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=days * 86400,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
        path="/",
    )


# ---- identity ------------------------------------------------------------------------------------------------
@router.post("/auth/guest", tags=["account"], dependencies=[Depends(rate_limit("guest", 20, 3600))])
def guest(request: Request, response: Response, body: GuestIn, user: OptionalUser):
    """Start without an account. Guest data is deleted after a week without use."""
    service = get_service(request)
    if user is not None:
        return user_dict(user)
    user, token = service.accounts.create_guest(body.language)
    if service.settings.demo:  # the browser demo is a private, single-user copy, so its visitor may see everything
        with service.repo.Session.begin() as s:
            s.get(User, user.id).role = "admin"
        user.role = "admin"
    _set_cookie(request, response, token, service.settings.guest_days)
    service.analytics.record("guest_started")
    return user_dict(user)


@router.post("/auth/register", tags=["account"], dependencies=[Depends(rate_limit("register", 10, 3600))])
def register(request: Request, response: Response, body: Registration, user: OptionalUser):
    service = get_service(request)
    if user is not None and not user.is_guest:
        raise HTTPException(409, "you are already signed in")
    try:
        created, token = service.accounts.register(body.email, body.password, body.name, guest=user)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
    _set_cookie(request, response, token, service.settings.session_days)
    service.accounts.record_security_event("register", actor=created.id, client=client_pseudonym(request))
    service.analytics.record("account_created")
    return user_dict(created)


@router.post("/auth/login", tags=["account"], dependencies=[Depends(rate_limit("login", 10, 300))])
def login(request: Request, response: Response, body: Credentials):
    service = get_service(request)
    result = service.accounts.login(body.email, body.password)
    if result is None:
        service.accounts.record_security_event("login_failed", client=client_pseudonym(request))
        raise HTTPException(401, "the email or password is not right")
    user, token = result
    _set_cookie(request, response, token, service.settings.session_days)
    service.accounts.record_security_event("login", actor=user.id, client=client_pseudonym(request))
    return user_dict(user)


@router.post("/auth/logout", tags=["account"])
def logout(request: Request, response: Response, user: OptionalUser):
    if user is not None:
        get_service(request).accounts.logout(request.cookies[COOKIE])
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me", tags=["account"])
def me(user: OptionalUser):
    return user_dict(user) if user else None


@router.patch("/me", tags=["account"])
def patch_me(request: Request, user: CurrentUser, body: UserPatch):
    try:
        return user_dict(get_service(request).accounts.update_user(user.id, name=body.name, language=body.language))
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/me/export", tags=["privacy"])
def export(request: Request, user: CurrentUser):
    """Everything stored about the signed-in person."""
    return get_service(request).accounts.export(user.id)


@router.delete("/me", tags=["privacy"])
def delete_me(request: Request, response: Response, user: CurrentUser):
    """Delete the account with its profile, files, conversations and applications."""
    service = get_service(request)
    service.delete_user(user.id)
    service.accounts.record_security_event("account_deleted", client=client_pseudonym(request))
    response.delete_cookie(COOKIE, path="/")
    return {"deleted": True}


# ---- profile -------------------------------------------------------------------------------------------------
def _profile(service: Any, user_id: str, skip: str = "") -> dict[str, Any]:
    facts, provenance = service.accounts.profile(user_id)
    known = sum(f in facts for f in PROFILE_CORE)
    question = service.next_question(facts, frozenset(skip.split(",")) & set(ASKABLE_FIELDS))
    return {
        "facts": facts,
        "provenance": provenance,
        "completion": {
            "known": known,
            "total": len(PROFILE_CORE),
            "missing": [f for f in PROFILE_CORE if f not in facts],
        },
        "next_question": question,
    }


@router.get("/profile", tags=["profile"])
def get_profile(request: Request, user: CurrentUser, skip: str = ""):
    """Saved facts and the next question worth asking. `skip` is a comma-separated list of fields to leave out."""
    return _profile(get_service(request), user.id, skip[:600])


@router.put("/profile", tags=["profile"])
def put_profile(request: Request, user: CurrentUser, body: FactsIn, skip: str = ""):
    """Save facts the person has stated. A null clears a field."""
    service = get_service(request)
    if unknown := set(body.facts) - set(ASKABLE_FIELDS):
        raise HTTPException(422, f"unknown field: {sorted(unknown)[0]}")
    try:
        service.accounts.update_profile(user.id, body.facts, body.source)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _profile(service, user.id, skip[:600])


# ---- recommendations and dashboard ---------------------------------------------------------------------------
@router.get("/recommendations", tags=["recommendations"])
def recommendations(request: Request, user: CurrentUser):
    service = get_service(request)
    facts, _ = service.accounts.profile(user.id)
    out = service.recommend(facts, user.id)
    out["analytics"] = Analytics.personal(out)
    if facts:
        groups = {r["scheme_id"]: r["group"] for r in out["results"]}
        service.analytics.record("recommendation", groups=groups)
    return out


@router.post("/recommendations", tags=["recommendations"], dependencies=[Depends(rate_limit("recommend", 60, 60))])
def recommend_for(request: Request, body: FactsIn):
    """Evaluate a profile without an account. Nothing is stored."""
    try:
        out = get_service(request).recommend(body.facts)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    out["analytics"] = Analytics.personal(out)
    return out


@router.get("/dashboard", tags=["dashboard"])
def dashboard(request: Request, user: CurrentUser):
    service = get_service(request)
    rec = recommendations(request, user)
    profile = _profile(service, user.id)
    applications = service.tracker.list(user.id)
    documents = service.documents.list(user.id)
    reminders = [r for r in service.tracker.reminders(user.id) if not r["done"]]
    for d in documents:
        if d["expiry"] and d["expiry"]["state"] != "ok":
            reminders.append(
                {
                    "id": None,
                    "document_id": d["id"],
                    "application_id": None,
                    "title": d["file_name"],
                    "doc_type": d["doc_type"],
                    "due_on": d["expiry"]["on"],
                    "done": False,
                    "urgency": due_status(d["expiry"]["on"], date.today()),
                    "kind": "document_expiry",
                }
            )
    activity = [
        {"kind": e["kind"], "status": e["status"], "note": e["note"], "at": e["at"], "scheme_id": a["scheme_id"]}
        for a in applications
        for e in a["events"]
    ]
    activity += [
        {
            "kind": "document_uploaded",
            "status": d["status"],
            "note": d["file_name"],
            "at": d["created_at"],
            "scheme_id": None,
        }
        for d in documents
    ]
    needed: dict[str, dict[str, Any]] = {}
    for r in rec["results"]:
        if r["group"] == "eligible":
            for d in r["documents"]:
                if not d["have"]:
                    needed.setdefault(d["kind"], {**d, "schemes": []})["schemes"].append(r["scheme_id"])
    slim = [{k: v for k, v in r.items() if k not in ("certificate", "documents", "cautions")} for r in rec["results"]]
    return {
        "user": user_dict(user),
        "profile": profile,
        "counts": rec["counts"],
        "top": [r for r in slim if r["group"] == "eligible"][:4],
        "almost": [r for r in slim if r["group"] == "needs_info"][:4],
        "missing_documents": sorted(needed.values(), key=lambda d: -len(d["schemes"])),
        "applications": applications,
        "documents": {"total": len(documents), "review": sum(d["status"] == "needs_review" for d in documents)},
        "reminders": sorted(reminders, key=lambda r: str(r["due_on"]))[:8],
        "activity": sorted(activity, key=lambda a: str(a["at"]), reverse=True)[:10],
    }
