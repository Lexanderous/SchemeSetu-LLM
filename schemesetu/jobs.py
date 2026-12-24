"""Database-backed background jobs.

Jobs are rows, so work queued before a restart is resumed afterwards. A small in-process pool runs them; that is
enough for one server and needs no broker. On PostgreSQL several servers can share the table, because a job is
claimed with a conditional update.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from schemesetu.db.models import Job

log = logging.getLogger(__name__)
Handler = Callable[[dict[str, Any]], dict[str, Any] | None]
MAX_ATTEMPTS = 3


class JobQueue:
    def __init__(self, session: sessionmaker, mode: str = "thread", workers: int = 2) -> None:
        self.Session = session
        self.mode = mode
        self.handlers: dict[str, Handler] = {}
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="job") if mode == "thread" else None

    def register(self, kind: str, handler: Handler) -> None:
        self.handlers[kind] = handler

    def submit(self, kind: str, payload: dict[str, Any]) -> int:
        if kind not in self.handlers:
            raise KeyError(f"no handler for job kind {kind!r}")
        with self.Session.begin() as s:
            job = Job(kind=kind, payload=payload)
            s.add(job)
            s.flush()
            job_id = job.id
        self._dispatch(job_id)
        return job_id

    def _dispatch(self, job_id: int) -> None:
        if self._pool is None:
            self.run(job_id)
        else:
            self._pool.submit(self.run, job_id)

    def run(self, job_id: int) -> None:
        with self.Session.begin() as s:
            claimed = s.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == "queued")
                .values(status="running", attempts=Job.attempts + 1)
            ).rowcount
            if not claimed:
                return
            job = s.get(Job, job_id)
            kind, payload = job.kind, dict(job.payload)
        try:
            result = self.handlers[kind](payload)
            values: dict[str, Any] = {"status": "done", "result": result, "error": None}
        except Exception as exc:
            log.exception("job %s (%s) failed", job_id, kind)
            values = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:500]}
        with self.Session.begin() as s:
            s.execute(update(Job).where(Job.id == job_id).values(**values, finished_at=datetime.now(UTC)))

    def resume(self) -> int:
        """Requeue work a previous process left behind. A job that keeps dying is failed, not retried forever."""
        with self.Session.begin() as s:
            s.execute(
                update(Job)
                .where(Job.status == "running", Job.attempts >= MAX_ATTEMPTS)
                .values(status="failed", error="interrupted repeatedly", finished_at=datetime.now(UTC))
            )
            s.execute(update(Job).where(Job.status == "running").values(status="queued"))
            ids = list(s.scalars(select(Job.id).where(Job.status == "queued").order_by(Job.id)))
        for job_id in ids:
            self._dispatch(job_id)
        return len(ids)

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
