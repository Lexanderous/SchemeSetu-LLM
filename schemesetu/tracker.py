"""Application tracker. Everything here is what the user recorded; nothing is fetched from a government system."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from schemesetu.accounts import due_status
from schemesetu.catalog import DOCUMENT_KINDS
from schemesetu.db.models import Application, ApplicationEvent, ChecklistItem, Reminder, UserDocument

STATUSES = (
    "interested",
    "preparing_documents",
    "ready_to_apply",
    "submitted",
    "under_review",
    "more_info_required",
    "approved",
    "rejected",
)
FINAL = ("approved", "rejected")


class TrackerError(ValueError):
    pass


class Tracker:
    def __init__(self, session: sessionmaker) -> None:
        self.Session = session

    def _own(self, s: Any, user_id: str, app_id: str) -> Application:
        app = s.get(Application, app_id)
        if app is None or app.user_id != user_id:
            raise KeyError(app_id)  # the same answer for "missing" and "someone else's"
        return app

    def create(self, user_id: str, entry: dict[str, Any]) -> tuple[str, bool]:
        """Start tracking a scheme. Returns (id, created); adding a scheme twice returns the existing one."""
        sid = entry["scheme_id"]
        try:
            with self.Session.begin() as s:
                app = Application(user_id=user_id, scheme_id=sid)
                s.add(app)
                s.flush()
                s.add(ApplicationEvent(application_id=app.id, kind="status", status="interested"))
                held = {
                    d.doc_type: d.id
                    for d in s.scalars(
                        select(UserDocument).where(UserDocument.user_id == user_id, UserDocument.status == "confirmed")
                    )
                }
                for kind in entry["documents"]:
                    s.add(
                        ChecklistItem(
                            application_id=app.id,
                            doc_kind=kind,
                            label=DOCUMENT_KINDS[kind],
                            done=kind in held,
                            document_id=held.get(kind),
                        )
                    )
                return app.id, True
        except IntegrityError:
            with self.Session() as s:
                q = select(Application.id).where(Application.user_id == user_id, Application.scheme_id == sid)
                return s.scalar(q), False

    def list(self, user_id: str) -> list[dict[str, Any]]:
        with self.Session() as s:
            apps = s.scalars(
                select(Application).where(Application.user_id == user_id).order_by(Application.updated_at.desc())
            )
            return [self._dict(s, a) for a in apps]

    def get(self, user_id: str, app_id: str) -> dict[str, Any]:
        with self.Session() as s:
            return self._dict(s, self._own(s, user_id, app_id))

    @staticmethod
    def _dict(s: Any, app: Application) -> dict[str, Any]:
        events = s.scalars(
            select(ApplicationEvent)
            .where(ApplicationEvent.application_id == app.id)
            .order_by(ApplicationEvent.at, ApplicationEvent.id)
        ).all()
        items = s.scalars(
            select(ChecklistItem).where(ChecklistItem.application_id == app.id).order_by(ChecklistItem.id)
        ).all()
        reminders = s.scalars(select(Reminder).where(Reminder.application_id == app.id).order_by(Reminder.due_on)).all()
        return {
            "id": app.id,
            "scheme_id": app.scheme_id,
            "status": app.status,
            "reference": app.reference,
            "created_at": app.created_at,
            "updated_at": app.updated_at,
            "events": [{"id": e.id, "kind": e.kind, "status": e.status, "note": e.note, "at": e.at} for e in events],
            "checklist": [
                {"id": i.id, "kind": i.doc_kind, "label": i.label, "done": i.done, "document_id": i.document_id}
                for i in items
            ],
            "reminders": [reminder_dict(r) for r in reminders],
        }

    def set_status(self, user_id: str, app_id: str, status: str, note: str | None, reference: str | None) -> None:
        if status not in STATUSES:
            raise TrackerError(f"status must be one of {', '.join(STATUSES)}")
        with self.Session.begin() as s:
            app = self._own(s, user_id, app_id)
            if reference is not None:
                app.reference = reference.strip()[:80] or None
            if status != app.status or note:
                s.add(ApplicationEvent(application_id=app.id, kind="status", status=status, note=note))
            app.status = status
            app.updated_at = datetime.now(UTC)

    def add_note(self, user_id: str, app_id: str, note: str) -> None:
        with self.Session.begin() as s:
            app = self._own(s, user_id, app_id)
            s.add(ApplicationEvent(application_id=app.id, kind="note", note=note))
            app.updated_at = datetime.now(UTC)

    def check_item(self, user_id: str, app_id: str, item_id: int, done: bool) -> None:
        with self.Session.begin() as s:
            app = self._own(s, user_id, app_id)
            item = s.get(ChecklistItem, item_id)
            if item is None or item.application_id != app.id:
                raise KeyError(item_id)
            if item.done != done:
                item.done = done
                if done:
                    s.add(ApplicationEvent(application_id=app.id, kind="document", note=item.label))
                app.updated_at = datetime.now(UTC)

    def attach_document(self, user_id: str, doc_kind: str, document_id: str) -> int:
        """Tick a confirmed document off every open checklist that asks for it."""
        with self.Session.begin() as s:
            rows = s.scalars(
                select(ChecklistItem)
                .join(Application, Application.id == ChecklistItem.application_id)
                .where(Application.user_id == user_id, ChecklistItem.doc_kind == doc_kind)
                .where(Application.status.not_in(FINAL))
            ).all()
            for item in rows:
                if not item.done:
                    item.done = True
                    s.add(ApplicationEvent(application_id=item.application_id, kind="document", note=item.label))
                item.document_id = document_id
            return len(rows)

    def delete(self, user_id: str, app_id: str) -> None:
        with self.Session.begin() as s:
            s.delete(self._own(s, user_id, app_id))

    # ---- reminders -----------------------------------------------------------------------------------
    def reminders(self, user_id: str) -> list[dict[str, Any]]:
        with self.Session() as s:
            rows = s.scalars(select(Reminder).where(Reminder.user_id == user_id).order_by(Reminder.due_on))
            return [reminder_dict(r) for r in rows]

    def add_reminder(self, user_id: str, title: str, due_on: date, app_id: str | None) -> int:
        with self.Session.begin() as s:
            if app_id is not None:
                self._own(s, user_id, app_id)
            r = Reminder(user_id=user_id, application_id=app_id, title=title, due_on=due_on)
            s.add(r)
            s.flush()
            return r.id

    def update_reminder(self, user_id: str, reminder_id: int, done: bool | None, remove: bool = False) -> None:
        with self.Session.begin() as s:
            r = s.get(Reminder, reminder_id)
            if r is None or r.user_id != user_id:
                raise KeyError(reminder_id)
            if remove:
                s.execute(delete(Reminder).where(Reminder.id == reminder_id))
            elif done is not None:
                r.done = done


def reminder_dict(r: Reminder) -> dict[str, Any]:
    return {
        "id": r.id,
        "application_id": r.application_id,
        "title": r.title,
        "due_on": r.due_on,
        "done": r.done,
        "urgency": due_status(r.due_on),
    }
