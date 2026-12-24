from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None or raw == "" else raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    return int(_env(name) or default)


@dataclass
class Settings:
    """Runtime configuration. Every field has a matching environment variable (see .env.example)."""

    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./schemesetu.db"))
    admin_token: str | None = field(default_factory=lambda: _env("SCHEMESETU_ADMIN_TOKEN") or None)
    population_size: int = field(
        default_factory=lambda: max(100, _int("SCHEMESETU_POPULATION", 2000))
    )  # question choice needs people
    seed_corpus: str = field(default_factory=lambda: _env("SCHEMESETU_CORPUS", "catalog"))
    cors_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in _env("SCHEMESETU_CORS_ORIGINS").split(",") if o.strip()]
    )

    # accounts and privacy
    secret_key: str | None = field(default_factory=lambda: _env("SCHEMESETU_SECRET_KEY") or None)
    storage_dir: Path = field(default_factory=lambda: Path(_env("SCHEMESETU_STORAGE_DIR", "./storage")))
    session_days: int = field(default_factory=lambda: _int("SCHEMESETU_SESSION_DAYS", 14))
    guest_days: int = field(default_factory=lambda: _int("SCHEMESETU_GUEST_DAYS", 7))
    document_retention_days: int = field(default_factory=lambda: _int("SCHEMESETU_DOCUMENT_RETENTION_DAYS", 180))
    admin_email: str | None = field(default_factory=lambda: _env("SCHEMESETU_ADMIN_EMAIL") or None)
    admin_password: str | None = field(default_factory=lambda: _env("SCHEMESETU_ADMIN_PASSWORD") or None)
    rate_limits: bool = field(default_factory=lambda: _flag("SCHEMESETU_RATE_LIMITS", True))
    trust_proxy: bool = field(default_factory=lambda: _flag("SCHEMESETU_TRUST_PROXY", False))

    # uploads
    max_upload_mb: int = field(default_factory=lambda: _int("SCHEMESETU_MAX_UPLOAD_MB", 10))
    max_pages: int = field(default_factory=lambda: _int("SCHEMESETU_MAX_PAGES", 60))
    ocr_languages: str = field(default_factory=lambda: _env("SCHEMESETU_OCR_LANGUAGES", "eng+hin+ben"))

    # retrieval models
    embedder: str = field(default_factory=lambda: _env("SCHEMESETU_EMBEDDER", "lsa"))
    reranker: str = field(default_factory=lambda: _env("SCHEMESETU_RERANKER", "lexical"))
    model_dir: Path = field(default_factory=lambda: Path(_env("SCHEMESETU_MODEL_DIR", "./models")))

    # background work: "thread" runs a worker pool, "inline" runs jobs in the request (tests, browser demo)
    jobs: str = field(default_factory=lambda: _env("SCHEMESETU_JOBS", "thread"))
    log_json: bool = field(default_factory=lambda: _flag("SCHEMESETU_LOG_JSON", False))
    demo: bool = field(default_factory=lambda: _flag("SCHEMESETU_DEMO", False))

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgresql", "postgres"))

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url
