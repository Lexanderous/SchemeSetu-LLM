"""Schema management.

`upgrade` brings any database to the current schema: a new one, a v1 database that predates migrations (it is
stamped with the v1 baseline first, so its rows are kept), or an earlier 2.x one.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, inspect, text

log = logging.getLogger(__name__)
V1_TABLES = frozenset({"rule_versions", "guideline_chunks", "interview_sessions", "eligibility_audit"})
V1_REVISION = "0001"


def alembic_config(connection: Any, **attributes: Any):
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.attributes.update(connection=connection, **attributes)
    return cfg


def upgrade(engine: Engine) -> None:
    postgres = engine.dialect.name == "postgresql"
    try:
        from alembic import command
    except ImportError:  # Pyodide demo: always a fresh in-memory database, so there is nothing to migrate
        from schemesetu.db.models import Base

        Base.metadata.create_all(engine)
        return
    with engine.begin() as conn:
        if postgres:
            conn.execute(text("SELECT pg_advisory_xact_lock(724001)"))  # several workers may start together
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        cfg = alembic_config(conn)
        tables = set(inspect(conn).get_table_names())
        if "alembic_version" not in tables and V1_TABLES <= tables:
            log.info("existing v1 database found; stamping baseline before upgrading")
            command.stamp(cfg, V1_REVISION)
        command.upgrade(cfg, "head")
