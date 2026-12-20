"use strict";

const API = "/api/v1";
const LABEL = { eligible: "Eligible", not_eligible: "Not eligible", needs_more_info: "Needs more information" };
let session = null;
let totalSchemes = 18;

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pretty = (s) => String(s).replace(/_/g, " ");

async function api(path, opts = {}) {
  if (window.SchemeSetuLocal) {
    // Static demo: the Python backend runs in the browser (Pyodide); see scripts/build_static_demo.py.
    const out = await window.SchemeSetuLocal(opts.method || "GET", path, opts.body || null);
    if (out.status >= 400) throw new Error(out.body.detail || `error ${out.status}`);
    return out.body;
  }
  const res = await fetch(API + path, { headers: { "Content-Type": "application/json", ...(opts.headers || {}) }, ...opts });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || res.statusText);
  return body;
}

// ---- tabs ------------------------------------------------------------------------------
document.querySelectorAll("nav .tab[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("nav .tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`#tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "review") loadReview();
  });
});

// ---- interview -------------------------------------------------------------------------
async function startInterview() {
  session = await api("/interview", { method: "POST" });
  render();
}

async function answer(field, value) {
  session = await api(`/interview/${session.session_id}/answer`, { method: "POST", body: JSON.stringify({ field, value }) });
  render();
}

function questionInput(q) {
  if (q.type === "bool") {
    return `<div class="options"><button class="opt" data-v="true">Yes</button><button class="opt" data-v="false">No</button></div>`;
  }
  if (q.type === "enum") {
    return `<div class="options">${q.values.map((v) => `<button class="opt" data-v="${esc(v)}">${esc(pretty(v))}</button>`).join("")}</div>`;
  }
  return `<form class="row gap" id="num-form"><input id="num-input" type="number" step="any" min="0" required placeholder="${esc(q.unit || "")}"><button>Next</button></form>`;
}

function render() {
  const q = session.next_question;
  const decided = session.results.filter((r) => r.verdict !== "needs_more_info").length;
  totalSchemes = session.results.length || totalSchemes;
  $("#progress-text").textContent = session.done
    ? `All ${totalSchemes} schemes decided after ${session.asked.length} questions`
    : `${decided} of ${totalSchemes} schemes decided - question ${session.asked.length + 1}`;
  $("#progress-bar").style.width = `${(100 * decided) / totalSchemes}%`;

  if (q) {
    $("#question").innerHTML = `<div class="qtext">${esc(q.text)}</div>
      <div class="qmeta">${q.undecided_schemes} schemes still open - expected to settle ${q.expected_gain.toFixed(2)} of them</div>
      ${questionInput(q)}`;
    document.querySelectorAll("#question .opt").forEach((b) =>
      b.addEventListener("click", () => answer(q.field, b.dataset.v)));
    const form = $("#num-form");
    if (form) {
      $("#num-input").focus();
      form.addEventListener("submit", (e) => { e.preventDefault(); answer(q.field, $("#num-input").value); });
    }
  } else {
    $("#question").innerHTML = `<div class="qtext">Done.</div><p class="hint">Click any scheme to see the proof, the cited clauses and the verifiable certificate.</p>`;
  }

  $("#facts").innerHTML = Object.entries(session.facts)
    .filter(([k]) => k !== "monthly_income")
    .map(([k, v]) => `<li><span>${esc(pretty(k))}</span><span>${esc(typeof v === "boolean" ? (v ? "yes" : "no") : pretty(v))}</span></li>`)
    .join("") || `<li><span class="hint">No answers yet.</span></li>`;

  const counts = { eligible: 0, not_eligible: 0, needs_more_info: 0 };
  session.results.forEach((r) => counts[r.verdict]++);
  $("#summary").innerHTML = Object.entries(counts).map(([k, n]) => `<span class="pill ${k}">${n} ${LABEL[k]}</span>`).join("");

  const order = { eligible: 0, needs_more_info: 1, not_eligible: 2 };
  const sorted = [...session.results].sort((a, b) => order[a.verdict] - order[b.verdict]);
  $("#results").innerHTML = sorted.map((r) => `
    <div class="scheme ${r.verdict}" data-sid="${esc(r.scheme_id)}">
      <div class="verdict">${LABEL[r.verdict]}</div>
      <h4>${esc(r.scheme_name)}</h4>
      <p>${esc(r.verdict === "not_eligible" ? (r.failed_conditions[0] || "") : r.verdict === "needs_more_info" ? "Needs: " + r.missing_fields.map(pretty).join(", ") : "All conditions met")}</p>
    </div>`).join("");
  document.querySelectorAll(".scheme").forEach((el) => el.addEventListener("click", () => showDetail(el.dataset.sid)));
}

function traceHtml(node) {
  const tag = `<span class="tag ${node.status}">${node.status}</span>`;
  if (node.type === "condition") {
    const obs = node.observed === null || node.observed === undefined ? "unknown" : pretty(node.observed);
    return `<div class="node">${tag}${esc(node.description)} <span class="hint">(you: ${esc(obs)})</span><br>
      <span class="quote">[${esc(node.section)}] "${esc(node.quote)}"</span></div>`;
  }
  const label = { all: "ALL of", any: "ANY of", not: "NOT" }[node.type];
  return `<div class="node">${tag}<b>${label}</b>${node.children.map(traceHtml).join("")}</div>`;
}

async function showDetail(sid) {
  const out = await api("/eligibility", { method: "POST", body: JSON.stringify({ profile: session.facts, schemes: [sid] }) });
  const r = out.results[0];
  $("#modal-content").innerHTML = `
    <h2>${esc(r.scheme_name)}</h2>
    <p><span class="pill ${r.verdict}">${LABEL[r.verdict]}</span></p>
    <p>${esc(r.explanation)}</p>
    <h3>Proof (three-valued evaluation)</h3>
    <div class="tree">${traceHtml(r.trace)}</div>
    <h3>Certificate</h3>
    <p class="hint">Binds this verdict to rule version <code>${esc(r.rule_digest)}</code> and the facts it used. Anyone can re-check it at <code>POST /api/v1/certificates/verify</code>.</p>
    <pre>${esc(JSON.stringify(r.certificate, null, 2))}</pre>
    <button id="verify-cert">Verify certificate now</button> <span id="verify-out" class="hint"></span>`;
  $("#modal").classList.remove("hidden");
  $("#verify-cert").addEventListener("click", async () => {
    const v = await api("/certificates/verify", { method: "POST", body: JSON.stringify({ certificate: r.certificate }) });
    $("#verify-out").textContent = v.valid ? "Valid: verdict reproduced by the engine." : `Invalid: ${v.reason}`;
  });
}
$("#modal-close").addEventListener("click", () => $("#modal").classList.add("hidden"));
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("#modal").classList.add("hidden"); });
$("#restart").addEventListener("click", startInterview);

// ---- search ----------------------------------------------------------------------------
async function doSearch() {
  const q = $("#search-q").value.trim();
  if (!q) return;
  const hits = await api(`/search?q=${encodeURIComponent(q)}&k=8`);
  $("#search-results").innerHTML = hits.map((h) => `<div class="hit"><div class="meta">${esc(h.scheme_id)} - clause ${esc(h.section)} (${esc(h.heading)}) - score ${h.score.toFixed(3)}</div>${esc(h.text)}</div>`).join("");
}
$("#search-go").addEventListener("click", doSearch);
$("#search-q").addEventListener("keydown", (e) => { if (e.key === "Enter") doSearch(); });

// ---- review ----------------------------------------------------------------------------
function adminHeaders() {
  const t = $("#admin-token").value.trim();
  return t ? { "X-API-Key": t } : {};
}

function clauseTable(clauses) {
  return `<table><tr><th>Condition</th><th>Clause</th><th>Confidence</th><th>Accepted</th></tr>${clauses.map((c) => `
    <tr><td>${c.negated ? "NOT " : ""}${esc(c.field)} ${esc(c.op)} ${esc(JSON.stringify(c.value))}<br><span class="quote">"${esc(c.quote)}"</span></td>
    <td>${esc(c.section)}</td><td>${c.confidence.toFixed(3)}</td><td>${c.accepted ? "yes" : "review"}</td></tr>`).join("")}</table>`;
}

$("#extract-go").addEventListener("click", async () => {
  $("#extract-result").innerHTML = `<p class="hint">Compiling...</p>`;
  try {
    const body = { scheme_id: $("#extract-scheme").value, corpus: $("#extract-corpus").value, extractor: $("#extract-extractor").value };
    const r = await api("/extract", { method: "POST", body: JSON.stringify(body), headers: adminHeaders() });
    $("#extract-result").innerHTML = `<p>Status: <span class="badge ${r.status}">${pretty(r.status)}</span>
      ${r.uncovered_clauses.length ? ` - clauses not covered: ${esc(r.uncovered_clauses.join(", "))}` : ""}</p>${clauseTable(r.clauses)}`;
    loadReview();
  } catch (e) {
    $("#extract-result").innerHTML = `<p class="hint">Error: ${esc(e.message)}</p>`;
  }
});

async function loadReview() {
  const items = await api("/review");
  $("#review-list").innerHTML = items.length ? items.map((r) => `
    <div class="hit"><div class="meta">#${r.id} - ${esc(r.scheme_id)} - ${esc(r.source)} - min confidence ${r.min_confidence ?? "n/a"} - <span class="badge ${esc(r.report?.status)}">${esc(pretty(r.report?.status || ""))}</span></div>
    ${r.report ? clauseTable(r.report.clauses) : ""}
    <div class="row gap" style="margin-top:8px"><button data-id="${r.id}" data-a="approve">Approve</button><button class="ghost" data-id="${r.id}" data-a="reject">Reject</button></div></div>`).join("")
    : `<p class="hint">Nothing waiting for review.</p>`;
  document.querySelectorAll("#review-list button").forEach((b) => b.addEventListener("click", async () => {
    try {
      await api(`/review/${b.dataset.id}`, { method: "POST", body: JSON.stringify({ action: b.dataset.a }), headers: adminHeaders() });
      loadReview();
    } catch (e) { alert(e.message); }
  }));
}

async function init() {
  if (window.SchemeSetuReady) await window.SchemeSetuReady;
  const schemes = await api("/schemes");
  $("#extract-scheme").innerHTML = schemes.map((s) => `<option value="${esc(s.scheme_id)}">${esc(s.short_name)}</option>`).join("");
  await startInterview();
}
init().catch((e) => { $("#question").innerHTML = `<p class="hint">Failed to load: ${esc(e.message)}</p>`; });
