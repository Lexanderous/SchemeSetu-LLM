"use strict";
// Starts the SchemeSetu Python backend inside the browser with Pyodide.
const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";

function bootStatus(text) {
  const el = document.getElementById("boot-status");
  if (el) el.textContent = text;
}

window.SchemeSetuReady = (async () => {
  try {
    bootStatus("Loading the Python runtime (first visit takes 10 to 20 seconds)...");
    const pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
    bootStatus("Loading numpy and pydantic...");
    await pyodide.loadPackage(["numpy", "pydantic"]);
    bootStatus("Loading SchemeSetu...");
    const bundle = await (await fetch("schemesetu-bundle.zip")).arrayBuffer();
    pyodide.unpackArchive(bundle, "zip", { extractDir: "/home/pyodide/app" });
    bootStatus("Building the rule engine and the interview model...");
    pyodide.runPython(`
import os, sys
os.environ["SCHEMESETU_DATA_DIR"] = "/home/pyodide/app/data"
sys.path.insert(0, "/home/pyodide/app")
from schemesetu.webdemo import BrowserAPI
_schemesetu_api = BrowserAPI()
`);
    const handle = pyodide.globals.get("_schemesetu_api").handle;
    let sklearnReady = null;
    window.SchemeSetuLocal = async (method, path, body) => {
      if (path.startsWith("/search") || path.startsWith("/extract")) {
        sklearnReady = sklearnReady || pyodide.loadPackage("scikit-learn");
        await sklearnReady;
      }
      return JSON.parse(handle(method, path, body));
    };
    document.getElementById("boot").classList.add("hidden");
  } catch (err) {
    bootStatus(`Failed to start: ${err}`);
    throw err;
  }
})();
