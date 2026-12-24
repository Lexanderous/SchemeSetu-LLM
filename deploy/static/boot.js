"use strict";
// Starts the SchemeSetu Python application inside the browser with Pyodide.
(() => {
  const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";
  // compiled packages come from the Pyodide distribution, pure Python ones are part of this site (wheels.json)
  const PACKAGES = [
    "sqlite3", "sqlalchemy", "numpy", "scikit-learn", "pydantic", "cryptography", "argon2-cffi", "pillow", "lxml",
    "beautifulsoup4", "anyio", "typing-extensions", "charset-normalizer", "httpx", "ssl", "micropip",
  ];

  const step = (text, share) => {
    const label = document.getElementById("boot-status");
    const bar = document.getElementById("boot-bar");
    if (label) label.textContent = text;
    if (bar) bar.style.transform = `scaleX(${share})`;
  };
  const bytesOf = async (url) => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url} answered ${r.status}`);
    return r.arrayBuffer();
  };

  async function start() {
    step("Loading Python. The first visit takes up to a minute, later visits are faster.", 0.05);
    const pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
    step("Loading the database, encryption and search libraries", 0.25);
    const bundle = bytesOf("schemesetu-bundle.zip");
    bundle.catch(() => {}); // reported below, where it is awaited
    await pyodide.loadPackage(PACKAGES);
    step("Loading SchemeSetu", 0.7);
    pyodide.unpackArchive(await bundle, "zip", { extractDir: "/app" });
    step("Reading the scheme catalogue and building the search index", 0.8);
    const server = await pyodide.runPythonAsync(`
import os, sys
os.environ["SCHEMESETU_DATA_DIR"] = "/app/data"
sys.path[:0] = ["/app", "/app/vendor"]
from schemesetu.webdemo import start
await start()
`);
    let last = Promise.resolve(); // one request at a time, as there is only one thread to serve them
    window.SchemeSetuLocal = (method, path, headers, body) => {
      const run = async () => {
        const pyHeaders = pyodide.toPy(headers);
        const pyBody = pyodide.toPy(body ?? new Uint8Array()).tobytes();
        const reply = await server.handle(method, path, pyHeaders, pyBody);
        const [status, replyHeaders, content] = reply.toJs({ dict_converter: Object.fromEntries });
        reply.destroy();
        return { status, headers: replyHeaders, body: content };
      };
      const result = last.then(run);
      last = result.catch(() => {});
      return result;
    };
    step("Ready", 1);
    document.getElementById("boot").remove();
  }

  window.SchemeSetuReady = start().catch((err) => {
    console.error(err);
    step("The demo could not start. Check your connection and reload the page. An up-to-date browser is needed.", 0);
    throw err;
  });
})();
