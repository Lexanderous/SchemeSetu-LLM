import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SCHEMESETU_LLM_BACKEND", "none")


@pytest.fixture(scope="session")
def gold():
    from schemesetu.corpus import load_gold_rules

    return load_gold_rules("dev")


@pytest.fixture()
def client(tmp_path):
    from fastapi.testclient import TestClient

    from schemesetu.api.app import create_app
    from schemesetu.config import Settings

    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    # the v1 contract, on the frozen v1 corpus
    settings = Settings(
        database_url=url,
        admin_token="secret",
        population_size=400,
        seed_corpus="dev",
        jobs="inline",
        rate_limits=False,
        secret_key="test-secret-key-that-is-long-enough-0123456789",
        storage_dir=tmp_path / "storage",
    )
    if url.startswith("postgres"):
        from sqlalchemy import create_engine

        from schemesetu.db.models import Base

        engine = create_engine(settings.sqlalchemy_url)
        Base.metadata.drop_all(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
        engine.dispose()
    with TestClient(create_app(settings)) as c:
        yield c
