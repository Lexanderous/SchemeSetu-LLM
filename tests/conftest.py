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
    settings = Settings(database_url=url, admin_token="secret", population_size=400)
    if url.startswith("postgres"):
        from sqlalchemy import create_engine

        from schemesetu.db.models import Base

        engine = create_engine(settings.sqlalchemy_url)
        Base.metadata.drop_all(engine)
        engine.dispose()
    with TestClient(create_app(settings)) as c:
        yield c
