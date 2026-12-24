import asyncio
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from schemesetu.api.app import STATIC, create_app
from schemesetu.config import Settings
from schemesetu.webdemo import LocalServer

ROOT = Path(__file__).resolve().parents[1]
WRITE = {"X-SchemeSetu": "1", "Content-Type": "application/json"}


def test_the_application_works_without_a_network(tmp_path):
    """The path a request takes in the browser demo: straight into the ASGI application, cookies kept by the adapter."""

    async def visit():
        settings = Settings(
            database_url=f"sqlite:///{tmp_path}/demo.db", storage_dir=tmp_path, demo=True, jobs="inline",
            population_size=100, rate_limits=False,
        )  # fmt: skip
        server = LocalServer(create_app(settings))
        await server.start()

        async def call(method, path, body=None):
            raw = json.dumps(body).encode() if body is not None else b""
            status, headers, content = await server.handle(method, "/api/v1" + path, WRITE, raw)
            assert "set-cookie" not in {k.lower() for k in headers}
            return status, content

        assert (await call("GET", "/documents"))[0] == 401
        status, _ = await call("POST", "/auth/guest", {"language": "en"})
        assert status in (200, 201) and server.cookies
        status, found = await call("GET", "/catalog?state=west_bengal")
        assert status == 200 and b"Kanyashree" in found
        status, _ = await call("GET", "/admin/overview")
        assert status == 200  # the demo is a private copy, so its visitor may look at everything
        cid = json.loads((await call("POST", "/conversations", {}))[1])["id"]
        question = {"text": "What is the income limit for Kanyashree?"}
        status, events = await call("POST", f"/conversations/{cid}/messages", question)
        assert status == 200 and b"1,20,000" in events
        await call("POST", "/auth/logout", {})
        assert (await call("GET", "/documents"))[0] == 401
        await server.stop()

    asyncio.run(visit())


@pytest.mark.skipif(not (STATIC / "index.html").exists(), reason="the web interface has not been built (make web)")
def test_static_build(tmp_path):
    out = tmp_path / "site"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_static_demo.py"), "--out", str(out)], check=True)
    html = (out / "index.html").read_text()
    assert 'id="boot"' in html and "boot.js" in html and "<!--boot-->" not in html
    names = set(zipfile.ZipFile(out / "schemesetu-bundle.zip").namelist())
    for name in (
        "schemesetu/webdemo.py",
        "data/catalog/rules/pm_kisan.json",
        "data/rules/gold/pm_kisan.json",
        "data/glossary.json",
        "vendor/fastapi/__init__.py",
    ):
        assert name in names, name
    assert not [n for n in names if ".env" in n or n.endswith((".db", ".key"))]
    assert "sdk: static" in (out / "README.md").read_text()


def test_space_metadata_within_hugging_face_limits():
    for readme in (ROOT / "deploy" / "static" / "README.md", ROOT / "deploy" / "huggingface" / "README.md"):
        meta = readme.read_text().split("---")[1]
        fields = dict(line.split(": ", 1) for line in meta.strip().splitlines())
        assert len(fields["short_description"]) <= 60, readme
        assert fields["sdk"] in ("static", "docker")
