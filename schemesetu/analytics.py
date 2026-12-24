"""Aggregates over what is really in the database. Empty tables produce empty charts, never sample data."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from schemesetu.db.models import Application, ErrorEvent, Job, UsageEvent, UserDocument

MIN_GROUP = 3  # admin breakdowns hide smaller groups so that one person's profile cannot be read off a chart


class Analytics:
    def __init__(self, session: sessionmaker) -> None:
        self.Session = session

    def record(self, kind: str, *, scheme_id: str | None = None, value: float | None = None, **meta: Any) -> None:
        with self.Session.begin() as s:
            s.add(UsageEvent(kind=kind, scheme_id=scheme_id, value=value, meta=meta))

    def record_error(self, request_id: str, path: str, exc: BaseException) -> None:
        tb = exc.__traceback__
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        where = f"{tb.tb_frame.f_code.co_filename.rsplit('/', 1)[-1]}:{tb.tb_lineno}" if tb else ""
        with self.Session.begin() as s:  # the message is left out: it can contain what the user typed
            s.add(ErrorEvent(request_id=request_id, path=path[:200], error_type=type(exc).__name__, location=where))

    @staticmethod
    def personal(recommendation: dict[str, Any]) -> dict[str, Any]:
        """Charts for one user's own results."""
        missing, failed, categories = Counter(), Counter(), Counter()
        for r in recommendation["results"]:
            if r["group"] == "needs_info":
                missing.update(r["missing_fields"])
            if r["group"] == "not_eligible":
                failed.update({c["field"] for c in r["conditions"] if c["outcome"] == "failed" and c["needed"]})
            if r["group"] != "not_eligible":
                categories.update(r["categories"])
        documents = {
            d["kind"]: d for r in recommendation["results"] if r["group"] == "eligible" for d in r["documents"]
        }
        return {
            "groups": recommendation["counts"],
            "missing_fields": [{"field": f, "schemes": n} for f, n in missing.most_common(10)],
            "failed_fields": [{"field": f, "schemes": n} for f, n in failed.most_common(10)],
            "categories": [{"category": c, "schemes": n} for c, n in categories.most_common()],
            "documents": {"have": sum(d["have"] for d in documents.values()), "needed": len(documents)},
        }

    @staticmethod
    def catalogue(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
        states: Counter[str] = Counter(e["state"] for e in entries.values() if e["state"] and e["status"] == "active")
        active = [e for e in entries.values() if e["status"] == "active"]
        return {
            "active": len(active),
            "central": sum(e["level"] == "central" for e in active),
            "states": dict(states),
            "categories": dict(Counter(c for e in active for c in e["categories"]).most_common()),
            "needs_human_check": sum(e["needs_human_check"] for e in active),
        }

    def admin(self, days: int = 30) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=days)
        with self.Session() as s:
            by_day: dict[str, Counter[str]] = {}
            kinds: Counter[str] = Counter()
            verdicts: dict[str, Counter[str]] = {}
            latency: list[float] = []
            unsupported = answers = 0
            for e in s.scalars(select(UsageEvent).where(UsageEvent.created_at >= since)):
                kinds[e.kind] += 1
                by_day.setdefault(e.created_at.date().isoformat(), Counter())[e.kind] += 1
                if e.kind == "recommendation":
                    for sid, group in e.meta.get("groups", {}).items():
                        verdicts.setdefault(sid, Counter())[group] += 1
                if e.kind == "answer":
                    answers += 1
                    unsupported += not e.meta.get("supported", True)
                    if e.value is not None:
                        latency.append(e.value)
            latency.sort()
            errors = [
                {
                    "request_id": x.request_id,
                    "path": x.path,
                    "error_type": x.error_type,
                    "location": x.location,
                    "at": x.created_at,
                }
                for x in s.scalars(select(ErrorEvent).order_by(ErrorEvent.id.desc()).limit(50))
            ]
            jobs = dict(s.execute(select(Job.status, func.count()).group_by(Job.status)).all())
            applications = dict(s.execute(select(Application.status, func.count()).group_by(Application.status)).all())
            documents = dict(s.execute(select(UserDocument.status, func.count()).group_by(UserDocument.status)).all())
        return {
            "days": days,
            "events": dict(kinds),
            "by_day": [{"day": d, **dict(c)} for d, c in sorted(by_day.items())],
            "schemes": [
                {"scheme_id": sid, **dict(c)}
                for sid, c in sorted(verdicts.items(), key=lambda kv: -kv[1]["eligible"])
                if sum(c.values()) >= MIN_GROUP
            ],
            "assistant": {
                "answers": answers,
                "unsupported": unsupported,
                "median_ms": latency[len(latency) // 2] if latency else None,
            },
            "applications": applications,
            "documents": documents,
            "jobs": jobs,
            "errors": errors,
        }
