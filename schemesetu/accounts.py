"""Accounts, sessions, profiles and privacy operations (export, deletion, retention)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from schemesetu.config import Settings
from schemesetu.db.models import (
    Application,
    ApplicationEvent,
    AuthSession,
    Conversation,
    InterviewSession,
    Message,
    Reminder,
    SecurityEvent,
    User,
    UserDocument,
    UserProfile,
)
from schemesetu.ontology import ASKABLE_FIELDS, coerce_value
from schemesetu.security import check_password, hash_password, hash_token, new_token

ROLES = ("citizen", "reviewer", "admin")
PROVENANCE = ("user", "interview", "document")
LANGUAGES = ("en", "hi", "bn", "ta", "te")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,185}\.[^@\s.]{2,}$")


class AccountError(ValueError):
    pass


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class Accounts:
    def __init__(self, session: sessionmaker, settings: Settings) -> None:
        self.Session = session
        self.settings = settings

    # ---- identity ------------------------------------------------------------------------------------
    @staticmethod
    def _validate(email: str, password: str) -> str:
        email = email.strip().lower()
        if not _EMAIL.match(email):
            raise AccountError("enter a valid email address")
        if len(password) < 10:
            raise AccountError("use at least 10 characters for the password")
        if len(password) > 200:
            raise AccountError("the password is too long")
        return email

    def ensure_admin(self) -> None:
        """Create or promote the administrator named in the environment."""
        email, password = self.settings.admin_email, self.settings.admin_password
        if not (email and password):
            return
        email = self._validate(email, password)
        with self.Session.begin() as s:
            user = s.scalar(select(User).where(User.email == email))
            if user is None:
                s.add(User(email=email, password_hash=hash_password(password), display_name="Admin", role="admin"))
            elif user.role != "admin":
                user.role = "admin"

    def create_guest(self, language: str = "en") -> tuple[User, str]:
        with self.Session.begin() as s:
            user = User(is_guest=True, language=language if language in LANGUAGES else "en")
            s.add(user)
            s.flush()
            token = self._open_session(s, user, self.settings.guest_days)
        return user, token

    def register(self, email: str, password: str, name: str, guest: User | None = None) -> tuple[User, str]:
        """Create an account. A guest keeps everything they have entered so far."""
        email = self._validate(email, password)
        try:
            with self.Session.begin() as s:
                user = s.get(User, guest.id) if guest is not None and guest.is_guest else None
                if user is None:
                    user = User()
                    s.add(user)
                user.email, user.password_hash = email, hash_password(password)
                user.display_name, user.is_guest = name.strip()[:80], False
                s.flush()
                s.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
                token = self._open_session(s, user, self.settings.session_days)
        except IntegrityError as exc:
            raise AccountError("that email address cannot be used; try signing in instead") from exc
        return user, token

    def login(self, email: str, password: str) -> tuple[User, str] | None:
        with self.Session.begin() as s:
            user = s.scalar(select(User).where(User.email == email.strip().lower()))
            ok = check_password(password, user.password_hash if user else None)
            if not ok or user is None or user.disabled:
                return None
            return user, self._open_session(s, user, self.settings.session_days)

    @staticmethod
    def _open_session(s: Any, user: User, days: int) -> str:
        token, digest = new_token()
        s.add(AuthSession(user_id=user.id, token_hash=digest, expires_at=datetime.now(UTC) + timedelta(days=days)))
        return token

    def authenticate(self, token: str | None) -> User | None:
        if not token:
            return None
        now = datetime.now(UTC)
        with self.Session() as s:
            row = s.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
            if row is None or _aware(row.expires_at) <= now:
                return None
            user = s.get(User, row.user_id)
            if user is None or user.disabled:
                return None
            if now - _aware(user.last_seen_at) > timedelta(hours=1):
                user.last_seen_at = now
                s.commit()
            return user

    def logout(self, token: str) -> None:
        with self.Session.begin() as s:
            s.execute(delete(AuthSession).where(AuthSession.token_hash == hash_token(token)))

    def update_user(self, user_id: str, *, name: str | None, language: str | None) -> User:
        with self.Session.begin() as s:
            user = s.get(User, user_id)
            if name is not None:
                user.display_name = name.strip()[:80]
            if language is not None:
                if language not in LANGUAGES:
                    raise AccountError(f"language must be one of {', '.join(LANGUAGES)}")
                user.language = language
            return user

    def list_users(self, limit: int = 200) -> list[User]:
        with self.Session() as s:
            q = select(User).where(User.is_guest.is_(False)).order_by(User.created_at.desc()).limit(limit)
            return list(s.scalars(q))

    def set_role(self, actor: User, user_id: str, role: str) -> User:
        if role not in ROLES:
            raise AccountError(f"role must be one of {', '.join(ROLES)}")
        if actor.id == user_id:
            raise AccountError("you cannot change your own role")
        with self.Session.begin() as s:
            user = s.get(User, user_id)
            if user is None or user.is_guest:
                raise KeyError(user_id)
            user.role = role
            s.execute(delete(AuthSession).where(AuthSession.user_id == user_id))  # old sessions end with the old role
            return user

    # ---- profile -------------------------------------------------------------------------------------
    def profile(self, user_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        with self.Session() as s:
            row = s.get(UserProfile, user_id)
            return (dict(row.facts), dict(row.provenance)) if row else ({}, {})

    def update_profile(
        self, user_id: str, changes: dict[str, Any], source: str, reference: str | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Merge confirmed facts. A null value clears the field. Unknown fields and bad values are rejected."""
        if source not in PROVENANCE:
            raise ValueError(source)
        clean: dict[str, Any] = {}
        for field, value in changes.items():
            if field not in ASKABLE_FIELDS:
                raise AccountError(f"unknown field: {field}")
            clean[field] = None if value is None else coerce_value(field, value)
        with self.Session.begin() as s:
            row = s.get(UserProfile, user_id)
            if row is None:
                row = UserProfile(user_id=user_id, facts={}, provenance={})
                s.add(row)
            facts, provenance = dict(row.facts), dict(row.provenance)
            for field, value in clean.items():
                if value is None:
                    facts.pop(field, None)
                    provenance.pop(field, None)
                else:
                    facts[field] = value
                    provenance[field] = {
                        "source": source,
                        "reference": reference,
                        "at": datetime.now(UTC).isoformat(timespec="seconds"),
                    }
            row.facts, row.provenance = facts, provenance
            return facts, provenance

    # ---- privacy -------------------------------------------------------------------------------------
    def export(self, user_id: str) -> dict[str, Any]:
        with self.Session() as s:
            user = s.get(User, user_id)
            facts, provenance = self.profile(user_id)
            conversations = []
            for c in s.scalars(select(Conversation).where(Conversation.user_id == user_id)):
                msgs = s.scalars(select(Message).where(Message.conversation_id == c.id).order_by(Message.id))
                conversations.append(
                    {
                        "title": c.title,
                        "created_at": c.created_at,
                        "messages": [{"role": m.role, "content": m.content, "at": m.created_at} for m in msgs],
                    }
                )
            applications = []
            for a in s.scalars(select(Application).where(Application.user_id == user_id)):
                events = s.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == a.id))
                applications.append(
                    {
                        "scheme_id": a.scheme_id,
                        "status": a.status,
                        "reference": a.reference,
                        "events": [{"kind": e.kind, "status": e.status, "note": e.note, "at": e.at} for e in events],
                    }
                )
            return {
                "account": {
                    "email": user.email,
                    "display_name": user.display_name,
                    "language": user.language,
                    "created_at": user.created_at,
                },
                "profile": {"facts": facts, "provenance": provenance},
                "documents": [
                    {"file_name": d.file_name, "type": d.doc_type, "extraction": d.extraction, "at": d.created_at}
                    for d in s.scalars(select(UserDocument).where(UserDocument.user_id == user_id))
                ],
                "conversations": conversations,
                "applications": applications,
                "reminders": [
                    {"title": r.title, "due_on": r.due_on, "done": r.done}
                    for r in s.scalars(select(Reminder).where(Reminder.user_id == user_id))
                ],
            }

    def delete_user(self, user_id: str) -> None:
        """Remove the account. Every personal table references users with ON DELETE CASCADE."""
        with self.Session.begin() as s:
            s.execute(delete(User).where(User.id == user_id))

    def expired_guests(self) -> list[str]:
        cutoff = datetime.now(UTC) - timedelta(days=self.settings.guest_days)
        with self.Session() as s:
            return list(s.scalars(select(User.id).where(User.is_guest.is_(True), User.last_seen_at < cutoff)))

    def purge_sessions(self) -> dict[str, int]:
        now = datetime.now(UTC)
        with self.Session.begin() as s:
            sessions = s.execute(delete(AuthSession).where(AuthSession.expires_at < now)).rowcount
            old = now - timedelta(days=self.settings.guest_days)
            interviews = s.execute(delete(InterviewSession).where(InterviewSession.updated_at < old)).rowcount
        return {"sessions": sessions, "anonymous_interviews": interviews}

    def record_security_event(
        self, action: str, *, actor: str | None = None, target: str | None = None, client: str | None = None
    ) -> None:
        with self.Session.begin() as s:
            s.add(SecurityEvent(action=action, actor=actor, target=target, client=client))

    def security_events(self, limit: int = 100) -> list[SecurityEvent]:
        with self.Session() as s:
            return list(s.scalars(select(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(limit)))

    def counts(self) -> dict[str, int]:
        with self.Session() as s:
            registered = s.scalar(select(func.count()).select_from(User).where(User.is_guest.is_(False)))
            guests = s.scalar(select(func.count()).select_from(User).where(User.is_guest.is_(True)))
            return {"registered": registered or 0, "guests": guests or 0}

    def disable(self, user_id: str, disabled: bool) -> None:
        with self.Session.begin() as s:
            s.execute(update(User).where(User.id == user_id).values(disabled=disabled))
            if disabled:
                s.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


def due_status(due: date, today: date | None = None) -> str:
    today = today or date.today()
    return "overdue" if due < today else "soon" if (due - today).days <= 30 else "later"
