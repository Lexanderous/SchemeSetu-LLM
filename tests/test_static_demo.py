import json
import subprocess
import sys
import zipfile
from pathlib import Path

from schemesetu.webdemo import BrowserAPI

ROOT = Path(__file__).resolve().parents[1]


def call(api, method, path, body=None):
    return json.loads(api.handle(method, path, json.dumps(body) if body is not None else None))


def test_browser_api_routes():
    api = BrowserAPI(population_size=300)
    state = call(api, "POST", "/interview")["body"]
    sid = state["session_id"]
    assert state["next_question"] and len(state["results"]) == 18
    state = call(api, "POST", f"/interview/{sid}/answer", {"field": "age", "value": "64"})["body"]
    assert state["facts"]["age"] == 64
    out = call(api, "POST", "/eligibility", {"profile": {"age": 64, "is_bpl": True}})["body"]
    by_id = {r["scheme_id"]: r for r in out["results"]}
    assert by_id["ignoaps"]["verdict"] == "eligible"
    assert call(api, "POST", "/certificates/verify", {"certificate": by_id["ignoaps"]["certificate"]})["body"]["valid"]
    assert call(api, "POST", "/eligibility", {"profile": {"gender": "robot"}})["status"] == 422
    assert call(api, "POST", "/extract", {"scheme_id": "pmjjby", "extractor": "llm"})["status"] == 400
    ext = call(api, "POST", "/extract", {"scheme_id": "pmjjby", "extractor": "pattern"})["body"]
    assert ext["status"] == "auto_approved"
    assert call(api, "POST", f"/review/{ext['rule_version_id']}", {"action": "approve"})["body"]["status"] == "approved"
    assert call(api, "GET", "/nowhere")["status"] == 404


def test_static_build(tmp_path):
    out = tmp_path / "site"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_static_demo.py"), "--out", str(out)], check=True)
    for name in ("index.html", "app.js", "boot.js", "style.css", "README.md", "schemesetu-bundle.zip"):
        assert (out / name).exists(), name
    names = zipfile.ZipFile(out / "schemesetu-bundle.zip").namelist()
    assert "schemesetu/webdemo.py" in names
    assert "data/rules/gold/pm_kisan.json" in names
    assert "sdk: static" in (out / "README.md").read_text()


def test_space_metadata_within_hugging_face_limits():
    for readme in (ROOT / "deploy" / "static" / "README.md", ROOT / "deploy" / "huggingface" / "README.md"):
        meta = readme.read_text().split("---")[1]
        fields = dict(line.split(": ", 1) for line in meta.strip().splitlines())
        assert len(fields["short_description"]) <= 60, readme
        assert fields["sdk"] in ("static", "docker")
