"""Build the static, serverless demo into a folder.

The output is the web interface plus a zip with the Python application, which Pyodide runs in the visitor's browser. Any
static host can serve it: a free Hugging Face static Space, GitHub Pages, or `python -m http.server`.

Usage (needs the interface built first, `make web`):
    python scripts/build_static_demo.py --out dist/static-demo
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "schemesetu" / "api" / "static"
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/pyodide.js"
# Pure Python packages the Pyodide distribution lacks. Pinned, and served from the site itself.
VENDOR = [
    "fastapi==0.128.0",
    "starlette==0.50.0",
    "annotated-doc==0.0.4",
    "python-multipart==0.0.21",
    "typing-inspection==0.4.2",
    "pgvector==0.4.2",
    "pdfminer.six==20251230",
]

OVERLAY = """
<style>
#boot{position:fixed;inset:0;display:grid;place-items:center;padding:24px;background:#f4f7f8;color:#12262e;z-index:99;font:17px/1.55 system-ui,sans-serif}
#boot>div{max-width:440px;width:100%}
#boot h1{font-size:30px;line-height:1.15;margin:18px 0 8px}
#boot p{margin:0 0 14px}
#boot .track{height:6px;border-radius:3px;background:#d3dfe3;overflow:hidden;margin:22px 0 12px}
#boot-bar{height:100%;background:#0b4f6c;transform:scaleX(0);transform-origin:left;transition:transform .6s}
#boot small{color:#48626c}
@media (prefers-color-scheme:dark){#boot{background:#0c191f;color:#e6eff2}#boot .track{background:#24393f}#boot-bar{background:#6fb6d1}#boot small{color:#9db4bc}}
@media (prefers-reduced-motion:reduce){#boot-bar{transition:none}}
</style>
<div id="boot" role="status"><div>
<img src="./favicon.svg" width="48" height="48" alt="">
<h1>Starting SchemeSetu</h1>
<p>This demo runs the whole service in your browser. What you enter never leaves this tab.</p>
<div class="track"><div id="boot-bar"></div></div>
<small id="boot-status">Loading</small>
</div></div>
<script src="PYODIDE" crossorigin="anonymous"></script>
<script src="./boot.js"></script>
""".replace("PYODIDE", PYODIDE)


def vendor(target: Path) -> None:
    """Unpack the pure Python wheels. A wheel is a zip, so no installation step runs."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--platform", "any",
             "--python-version", "3.13", "-d", tmp, *VENDOR],
            check=True,
        )  # fmt: skip
        for wheel in sorted(Path(tmp).glob("*.whl")):
            with zipfile.ZipFile(wheel) as zf:
                zf.extractall(target)


def bundle_files() -> list[Path]:
    files = [p for p in (ROOT / "schemesetu").rglob("*.py") if "__pycache__" not in p.parts]
    data = [p for p in (ROOT / "data").rglob("*") if p.is_file() and "eval" not in p.relative_to(ROOT / "data").parts]
    return sorted([*files, *data, *(ROOT / "reports").glob("*.json")])


def build(out: Path) -> None:
    if not (STATIC / "index.html").exists():
        raise SystemExit("build the interface first: make web")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(STATIC, out)

    html = (STATIC / "index.html").read_text(encoding="utf-8")
    if "<!--boot-->" not in html:
        raise SystemExit("index.html has no <!--boot--> marker")
    (out / "index.html").write_text(html.replace("<!--boot-->", OVERLAY), encoding="utf-8")
    shutil.copy(ROOT / "deploy" / "static" / "boot.js", out / "boot.js")
    shutil.copy(ROOT / "deploy" / "static" / "README.md", out / "README.md")

    with tempfile.TemporaryDirectory() as tmp:
        vendored = Path(tmp)
        vendor(vendored)
        extra = sorted(p for p in vendored.rglob("*") if p.is_file())
        # Fixed timestamps and permissions make the archive reproducible, so a deployed build can be verified by hash.
        with zipfile.ZipFile(out / "schemesetu-bundle.zip", "w", zipfile.ZIP_DEFLATED) as zf:
            entries = [(p, str(p.relative_to(ROOT))) for p in bundle_files()]
            entries += [(p, f"vendor/{p.relative_to(vendored)}") for p in extra]
            for path, name in entries:
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, path.read_bytes())
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"static demo written to {out} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="dist/static-demo")
    build(Path(parser.parse_args().out))
