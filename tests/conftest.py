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


H = {"X-SchemeSetu": "1"}  # what the web client sends with every state-changing request


@pytest.fixture(scope="module")
def platform(tmp_path_factory):
    """The full 2.0 application on the live catalogue."""
    from schemesetu.api.app import create_app
    from schemesetu.config import Settings

    root = tmp_path_factory.mktemp("platform")
    settings = Settings(
        database_url=f"sqlite:///{root / 'p.db'}",
        population_size=300,
        jobs="inline",
        rate_limits=False,
        admin_email="admin@example.org",
        admin_password="correct horse battery",
        secret_key="test-secret-key-that-is-long-enough-0123456789",
        storage_dir=root / "storage",
        embedder="lsa",
        reranker="lexical",
    )
    from fastapi.testclient import TestClient

    app = create_app(settings)
    with TestClient(app):
        yield app


@pytest.fixture()
def session(platform):
    """Factory for signed-in browsers that do not share cookies."""
    from fastapi.testclient import TestClient

    def make(role: str = "guest"):
        c = TestClient(platform, headers=H)
        if role == "admin":
            r = c.post("/api/v1/auth/login", json={"email": "admin@example.org", "password": "correct horse battery"})
        elif role == "guest":
            r = c.post("/api/v1/auth/guest", json={})
        else:
            return c
        assert r.status_code == 200, r.text
        return c

    return make
