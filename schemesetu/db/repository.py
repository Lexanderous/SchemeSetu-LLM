from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from schemesetu.config import Settings
from schemesetu.corpus import chunk_guideline, load_all_guidelines, load_gold_rules
from schemesetu.db.migrate import upgrade
from schemesetu.db.models import AuditRecord, GuidelineChunk, InterviewSession, RuleVersion
from schemesetu.dsl import SchemeRules
from schemesetu.retrieval import SearchHit, get_embedder

log = logging.getLogger(__name__)


class Repository:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        sqlite = settings.database_url.startswith("sqlite")
        if sqlite:
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
            if settings.database_url in ("sqlite://", "sqlite:///:memory:"):
                kwargs["poolclass"] = StaticPool
        self.engine = create_engine(settings.sqlalchemy_url, **kwargs)
        if sqlite:

            @event.listens_for(self.engine, "connect")
            def _pragmas(dbapi_connection: Any, _record: Any) -> None:
                cur = dbapi_connection.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()

        self.Session = sessionmaker(self.engine, expire_on_commit=False)
        self.embedder = get_embedder()

    # ---- lifecycle -------------------------------------------------------------------------
    def init(self) -> None:
        upgrade(self.engine)
        self.seed()

    def seed(self) -> None:
        corpus = self.settings.seed_corpus
        with self.Session.begin() as s:
            if not s.scalar(select(func.count()).select_from(RuleVersion)):
                for sid, rules in load_gold_rules(corpus).items():
                    s.add(
                        RuleVersion(
                            scheme_id=sid,
                            digest=rules.digest(),
                            status="approved",
                            source="gold",
                            payload=rules.model_dump(mode="json"),
                            min_confidence=1.0,
                            review_notes="seeded from human-verified gold rules",
                        )
                    )
                log.info("seeded gold rules")
            if not s.scalar(select(func.count()).select_from(GuidelineChunk)):
                chunks = [c for doc in load_all_guidelines(corpus).values() for c in chunk_guideline(doc)]
                vecs = self.embedder.embed([c.text for c in chunks])
                for c, v in zip(chunks, vecs, strict=True):
                    s.add(
                        GuidelineChunk(
                            chunk_id=c.chunk_id,
                            scheme_id=c.scheme_id,
                            section=c.section,
                            heading=c.heading,
                            text=c.text,
                            embedding=v.tolist(),
                        )
                    )
                log.info("indexed %d guideline chunks", len(chunks))

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True

    # ---- rules -----------------------------------------------------------------------------
    def active_rules(self) -> dict[str, SchemeRules]:
        with self.Session() as s:
            rows = s.scalars(select(RuleVersion).where(RuleVersion.status == "approved")).all()
            return {r.scheme_id: SchemeRules.model_validate(r.payload) for r in rows}

    def rule_versions(self, scheme_id: str | None = None, status: str | None = None) -> list[RuleVersion]:
        with self.Session() as s:
            q = select(RuleVersion).order_by(RuleVersion.id.desc())
            if scheme_id:
                q = q.where(RuleVersion.scheme_id == scheme_id)
            if status:
                q = q.where(RuleVersion.status == status)
            return list(s.scalars(q).all())

    def add_candidate(
        self, rules: SchemeRules, source: str, report: dict[str, Any], min_conf: float | None
    ) -> RuleVersion:
        with self.Session.begin() as s:
            rv = RuleVersion(
                scheme_id=rules.scheme_id,
                digest=rules.digest(),
                status="pending_review",
                source=source,
                payload=rules.model_dump(mode="json"),
                report=report,
                min_confidence=min_conf,
            )
            s.add(rv)
            s.flush()
            return rv

    def review(self, rule_id: int, approve: bool, notes: str | None) -> RuleVersion:
        with self.Session.begin() as s:
            rv = s.get(RuleVersion, rule_id)
            if rv is None:
                raise KeyError(rule_id)
            if rv.status != "pending_review":
                raise ValueError(f"rule version {rule_id} is {rv.status}, not pending_review")
            now = datetime.now(UTC)
            if approve:
                for old in s.scalars(
                    select(RuleVersion).where(RuleVersion.scheme_id == rv.scheme_id, RuleVersion.status == "approved")
                ):
                    old.status = "superseded"
                rv.status = "approved"
            else:
                rv.status = "rejected"
            rv.review_notes = notes
            rv.reviewed_at = now
            return rv

    # ---- retrieval -------------------------------------------------------------------------
    def search(self, query: str, k: int = 5, scheme_id: str | None = None) -> list[SearchHit]:
        q = self.embedder.embed([query])[0]
        with self.Session() as s:
            if self.engine.dialect.name == "postgresql":
                sql = (
                    "SELECT chunk_id, scheme_id, section, heading, text, 1 - (embedding <=> CAST(:q AS vector)) AS score "
                    "FROM guideline_chunks {where} ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k"
                )
                params: dict[str, Any] = {"q": json.dumps([float(x) for x in q]), "k": k}
                where = ""
                if scheme_id:
                    where, params["sid"] = "WHERE scheme_id = :sid", scheme_id
                rows = s.execute(text(sql.format(where=where)), params).all()
                return [SearchHit(r.chunk_id, r.scheme_id, r.section, r.heading, r.text, float(r.score)) for r in rows]
            stmt = select(GuidelineChunk)
            if scheme_id:
                stmt = stmt.where(GuidelineChunk.scheme_id == scheme_id)
            rows = list(s.scalars(stmt).all())
        if not rows:
            return []
        M = np.array([r.embedding for r in rows])
        scores = M @ q
        order = np.argsort(-scores)[:k]
        return [
            SearchHit(
                rows[i].chunk_id, rows[i].scheme_id, rows[i].section, rows[i].heading, rows[i].text, float(scores[i])
            )
            for i in order
        ]

    # ---- interview sessions -----------------------------------------------------------------
    def create_session(self) -> InterviewSession:
        with self.Session.begin() as s:
            sess = InterviewSession(facts={}, asked=[])
            s.add(sess)
            s.flush()
            return sess

    def get_session(self, session_id: str) -> InterviewSession | None:
        with self.Session() as s:
            return s.get(InterviewSession, session_id)

    def update_session(self, session_id: str, facts: dict[str, Any], asked: list[str]) -> None:
        with self.Session.begin() as s:
            sess = s.get(InterviewSession, session_id)
            if sess is None:
                raise KeyError(session_id)
            sess.facts = dict(facts)
            sess.asked = list(asked)

    # ---- audit -----------------------------------------------------------------------------
    def audit(self, certificates: list[dict[str, Any]]) -> None:
        with self.Session.begin() as s:
            for c in certificates:
                facts_hash = hashlib.sha256(json.dumps(c["facts"], sort_keys=True, default=str).encode()).hexdigest()
                s.add(
                    AuditRecord(
                        scheme_id=c["scheme_id"],
                        verdict=c["verdict"],
                        rule_digest=c["rule_digest"],
                        certificate_id=c["certificate_id"],
                        facts_hash=facts_hash,
                    )
                )

    def audit_stats(self) -> dict[str, int]:
        with self.Session() as s:
            rows = s.execute(select(AuditRecord.verdict, func.count()).group_by(AuditRecord.verdict)).all()
            return {v: int(n) for v, n in rows}
