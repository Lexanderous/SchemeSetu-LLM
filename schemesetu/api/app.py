"""FastAPI application."""

from __future__ import annotations

import logging
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from schemesetu import __version__
from schemesetu.api.deps import ReviewerUser, rate_limit
from schemesetu.api.routes import ROUTERS
from schemesetu.api.schemas import (
    AnswerIn,
    CertificateIn,
    EligibilityOut,
    ExtractIn,
    InterviewState,
    ProfileIn,
    ReviewIn,
)
from schemesetu.api.service import SchemeSetuService
from schemesetu.config import Settings
from schemesetu.corpus import load_guideline, section_role
from schemesetu.observability import configure_logging, request_id
from schemesetu.ontology import FIELD_MAP, coerce_value, ontology_json

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("schemesetu.api")


CSP = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
DOCS_CSP = (
    CSP.replace("default-src 'self'", "default-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'")
    .replace("style-src 'self'", "style-src 'self' https://cdn.jsdelivr.net")
    .replace("img-src 'self'", "img-src 'self' https://fastapi.tiangolo.com")
)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_json)
    service = SchemeSetuService(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        service.start()
        yield
        service.stop()

    app = FastAPI(
        title="SchemeSetu",
        version=__version__,
        description=(
            "Welfare scheme discovery, grounded answers and verifiable eligibility. Eligibility is always decided by "
            "the rule engine. Sign in with POST /api/v1/auth/guest or /auth/login; state-changing calls made with "
            "the session cookie need an `X-SchemeSetu: 1` header."
        ),
        lifespan=lifespan,
    )
    app.state.service = service
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials="*" not in settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def envelope(request: Request, call_next):
        t0 = time.perf_counter()
        rid = uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        try:
            try:
                response = await call_next(request)
            except Exception as exc:
                log.exception("unhandled error on %s %s", request.method, request.url.path)
                service.analytics.record_error(rid, getattr(request.scope.get("route"), "path", "unmatched"), exc)
                response = JSONResponse(
                    {"detail": "something went wrong on our side", "request_id": rid}, status_code=500
                )
            elapsed = 1000 * (time.perf_counter() - t0)
            path = getattr(request.scope.get("route"), "path", "unmatched")
            service.metrics.inc(f'http_requests_total|path="{path}",status="{response.status_code}"')
            response.headers["X-Response-Time-ms"] = f"{elapsed:.1f}"
            response.headers["X-Request-ID"] = rid
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            response.headers["Content-Security-Policy"] = DOCS_CSP if request.url.path in ("/docs", "/redoc") else CSP
            if request.url.path.startswith("/api/"):
                response.headers.setdefault("Cache-Control", "no-store")
                data = {"method": request.method, "path": path, "status": response.status_code, "ms": round(elapsed, 1)}
                log.info("%s %s %s", request.method, path, response.status_code, extra={"data": data})
            return response
        finally:
            request_id.reset(token)

    for router in ROUTERS:
        app.include_router(router)

    def summary(results) -> dict[str, int]:
        return dict(Counter(r.verdict for r in results))

    # ---- UI and ops -----------------------------------------------------------------------
    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(STATIC / "favicon.svg", headers={"Cache-Control": "public, max-age=86400"})

    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        if not (STATIC / "index.html").exists():
            return PlainTextResponse(
                "The API is running. Build the web interface with `make web`, or see /docs.", status_code=200
            )
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/healthz", tags=["ops"])
    def healthz():
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["ops"])
    def readyz():
        try:
            service.repo.ping()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"database unavailable: {exc}") from exc
        return {
            "status": "ready",
            "database": service.repo.engine.dialect.name,
            "active_rule_sets": len(service.rules),
            "llm_backend": service.llm.name if service.llm else None,
        }

    @app.get("/metrics", tags=["ops"], response_class=PlainTextResponse)
    def metrics():
        body = service.metrics.render()
        for verdict, n in service.repo.audit_stats().items():
            body += f'schemesetu_audited_decisions{{verdict="{verdict}"}} {n}\n'
        return body

    # ---- catalogue ------------------------------------------------------------------------
    @app.get("/api/v1/ontology", tags=["catalogue"])
    def ontology():
        return ontology_json()

    @app.get("/api/v1/schemes", tags=["catalogue"])
    def schemes():
        return [
            {
                "scheme_id": sid,
                "name": doc.title,
                "short_name": doc.short_name,
                "ministry": doc.ministry,
                "category": doc.category,
                "rule_digest": service.rules[sid].digest() if sid in service.rules else None,
            }
            for sid, doc in sorted(service.docs.items())
        ]

    @app.get("/api/v1/schemes/{scheme_id}", tags=["catalogue"])
    def scheme(scheme_id: str):
        doc = service.docs.get(scheme_id)
        if doc is None:
            raise HTTPException(404, f"unknown scheme {scheme_id}")
        rules = service.rules.get(scheme_id)
        return {
            "scheme_id": scheme_id,
            "name": doc.title,
            "ministry": doc.ministry,
            "category": doc.category,
            "clauses": [
                {"section": c.section, "heading": c.heading, "role": section_role(c.heading), "text": c.text}
                for c in doc.clauses
            ],
            "active_rule": rules.model_dump(mode="json") if rules else None,
            "rule_digest": rules.digest() if rules else None,
        }

    @app.get("/api/v1/search", tags=["catalogue"])
    def search(q: str, k: int = 5, scheme_id: str | None = None):
        return [hit.__dict__ for hit in service.repo.search(q, k=min(k, 20), scheme_id=scheme_id)]

    # ---- eligibility ----------------------------------------------------------------------
    @app.post(
        "/api/v1/eligibility",
        response_model=EligibilityOut,
        tags=["eligibility"],
        dependencies=[Depends(rate_limit("eligibility", 120, 60))],
    )
    def eligibility(body: ProfileIn):
        try:
            results = service.check(body.profile, body.schemes, llm_explain=body.explain_with_llm)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return EligibilityOut(summary=summary(results), results=results)

    @app.post("/api/v1/certificates/verify", tags=["eligibility"])
    def verify(body: CertificateIn):
        ok, reason, ours = service.verify(body.certificate)
        return {"valid": ok, "reason": reason, "issued_by_this_server": ours}

    # ---- adaptive interview ---------------------------------------------------------------
    def state(session_id: str) -> InterviewState:
        sess = service.repo.get_session(session_id)
        if sess is None:
            raise HTTPException(404, "unknown session")
        results = service.check(sess.facts, with_trace=False, audit=False)
        question = service.next_question(sess.facts)
        return InterviewState(
            session_id=sess.id,
            facts=sess.facts,
            asked=sess.asked,
            done=question is None,
            next_question=question,
            results=results,
        )

    @app.post("/api/v1/interview", response_model=InterviewState, tags=["interview"])
    def start_interview():
        service.metrics.inc("interviews_started_total")
        return state(service.repo.create_session().id)

    @app.get("/api/v1/interview/{session_id}", response_model=InterviewState, tags=["interview"])
    def get_interview(session_id: str):
        return state(session_id)

    @app.post("/api/v1/interview/{session_id}/answer", response_model=InterviewState, tags=["interview"])
    def answer(session_id: str, body: AnswerIn):
        sess = service.repo.get_session(session_id)
        if sess is None:
            raise HTTPException(404, "unknown session")
        if body.field not in FIELD_MAP or FIELD_MAP[body.field].is_derived:
            raise HTTPException(422, f"unknown or derived field {body.field!r}")
        try:
            value = coerce_value(body.field, body.value)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        facts = {**sess.facts, body.field: value}
        asked = sess.asked + ([body.field] if body.field not in sess.asked else [])
        service.repo.update_session(session_id, facts, asked)
        service.metrics.inc("interview_answers_total")
        return state(session_id)

    # ---- rule compilation and review (admin) ----------------------------------------------
    @app.post("/api/v1/extract", tags=["rules"])
    def extract(body: ExtractIn, _user: ReviewerUser):
        if body.text:
            sid = body.scheme_id or "custom_scheme"
            doc = service.parse_new_document(sid, body.title, body.text)
        elif body.scheme_id:
            try:
                doc = load_guideline(body.scheme_id, body.corpus)
            except FileNotFoundError as exc:
                raise HTTPException(404, f"unknown scheme {body.scheme_id}") from exc
        else:
            raise HTTPException(422, "provide scheme_id or text")
        try:
            result = service.compile(body.extractor, doc)
        except RuntimeError as exc:
            raise HTTPException(400, str(exc)) from exc
        rule_id = None
        rules = result.scheme_rules()
        if rules is not None:
            rv = service.repo.add_candidate(rules, result.extractor, result.to_json(), result.min_confidence)
            rule_id = rv.id
        return {"rule_version_id": rule_id, **result.to_json()}

    @app.get("/api/v1/review", tags=["rules"])
    def review_queue(_user: ReviewerUser, status: str = "pending_review", scheme_id: str | None = None):
        return [
            {
                "id": r.id,
                "scheme_id": r.scheme_id,
                "status": r.status,
                "source": r.source,
                "digest": r.digest,
                "min_confidence": r.min_confidence,
                "created_at": r.created_at,
                "rule": r.payload,
                "report": r.report,
                "review_notes": r.review_notes,
            }
            for r in service.repo.rule_versions(scheme_id=scheme_id, status=status)
        ]

    @app.post("/api/v1/review/{rule_id}", tags=["rules"])
    def review(rule_id: int, body: ReviewIn, _user: ReviewerUser):
        try:
            rv = service.repo.review(rule_id, body.action == "approve", body.notes)
        except KeyError as exc:
            raise HTTPException(404, "unknown rule version") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if rv.status == "approved":
            service.reload_rules()
        return {"id": rv.id, "scheme_id": rv.scheme_id, "status": rv.status}

    return app


app = create_app()
