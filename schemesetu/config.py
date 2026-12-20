from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", "sqlite:///./schemesetu.db"))
    admin_token: str | None = field(default_factory=lambda: os.environ.get("SCHEMESETU_ADMIN_TOKEN") or None)
    population_size: int = field(default_factory=lambda: int(os.environ.get("SCHEMESETU_POPULATION", "2000")))
    seed_corpus: str = field(default_factory=lambda: os.environ.get("SCHEMESETU_CORPUS", "dev"))
    cors_origins: list[str] = field(
        default_factory=lambda: [o for o in os.environ.get("SCHEMESETU_CORS_ORIGINS", "*").split(",") if o]
    )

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
