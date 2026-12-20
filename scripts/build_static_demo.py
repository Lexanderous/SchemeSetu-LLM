"""Build the static, serverless demo (Pyodide) into a folder.

The output is plain HTML/JS/CSS plus a zip of the Python package and data. It can be served by any static
host: a free Hugging Face static Space, GitHub Pages, or `python -m http.server`.

Usage:
    python scripts/build_static_demo.py --out dist/static-demo
"""

from __future__ import annotations

import argparse
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "schemesetu" / "api" / "static"
REPO_URL = "https://github.com/Lexanderous/schemesetu-neuro-symbolic-llm-project"

BOOT_OVERLAY = """
<div id="boot" class="boot"><div class="boot-card">
  <div class="logo">SS</div>
  <h2>Starting SchemeSetu</h2>
  <p id="boot-status">Loading...</p>
  <p class="hint">Everything runs in your browser with Pyodide: no server, and your answers never leave this page.</p>
</div></div>
"""

BOOT_CSS = """
.boot { position: fixed; inset: 0; background: rgba(17, 26, 51, .92); display: grid; place-items: center; z-index: 50; }
.boot.hidden { display: none; }
.boot-card { background: #fff; border-radius: 14px; padding: 28px 32px; max-width: 460px; text-align: center; }
.boot-card .logo { margin: 0 auto 10px; color: #fff; }
.boot-card h2 { margin: 0 0 8px; font-size: 18px; }
"""


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    html = (STATIC / "index.html").read_text()
    html = html.replace('href="/static/style.css"', 'href="style.css"')
    html = html.replace(
        '<script src="/static/app.js"></script>',
        '<script src="https://cdn.jsdelivr.net/pyodide/v0.28.3/full/pyodide.js"></script>\n'
        '<script src="boot.js"></script>\n<script src="app.js"></script>',
    )
    html = html.replace(
        '<a class="tab" href="/docs" target="_blank" rel="noopener">API</a>',
        f'<a class="tab" href="{REPO_URL}" target="_blank" rel="noopener">Source</a>',
    )
    html = html.replace("<body>", "<body>" + BOOT_OVERLAY, 1)
    html = html.replace(
        "<footer>Research prototype.",
        "<footer>Static demo: the engine runs in your browser; the full service (API, PostgreSQL, LLM compiler) "
        "is in the repository. Research prototype.",
    )
    for needle in ('href="style.css"', 'src="boot.js"', 'id="boot"', 'href="' + REPO_URL):
        assert needle in html, f"static build: {needle} missing from index.html"
    (out / "index.html").write_text(html)
    (out / "style.css").write_text((STATIC / "style.css").read_text() + BOOT_CSS)
    shutil.copy(STATIC / "app.js", out / "app.js")
    shutil.copy(ROOT / "deploy" / "static" / "boot.js", out / "boot.js")

    files = sorted((ROOT / "schemesetu").rglob("*.py"))
    for sub in ("guidelines", "guidelines_heldout", "rules/gold", "rules/gold_heldout"):
        files += sorted((ROOT / "data" / sub).glob("*"))
    # Deterministic archive (fixed timestamps and permissions) so a deployed build can be verified by hash.
    with zipfile.ZipFile(out / "schemesetu-bundle.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(str(path.relative_to(ROOT)), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    shutil.copy(ROOT / "deploy" / "static" / "README.md", out / "README.md")
    size = sum(p.stat().st_size for p in out.iterdir())
    print(f"static demo written to {out} ({size / 1024:.0f} KiB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="dist/static-demo")
    build(Path(parser.parse_args().out))
