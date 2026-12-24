import { Check, FlaskConical, Globe, Plus, RefreshCw, Trash2, Upload, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { Bars, Columns } from "../components/charts";
import { shortName } from "../components/scheme";
import { Async, Confirm, Dialog, Empty, Note, Tabs } from "../components/ui";
import { api, del, get, patch, post } from "../lib/api";
import { translate, useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { KBSource, SchemeCard } from "../lib/types";
import { Benchmarks } from "./Benchmarks";

/* The console is an internal tool and is kept in English. */
const stateName = (id: string) => translate("en", `s.${id}`);

interface Overview {
  days: number;
  events: Record<string, number>;
  by_day: ({ day: string } & Record<string, number | string>)[];
  schemes: { scheme_id: string; eligible?: number; needs_info?: number; not_eligible?: number }[];
  assistant: { answers: number; unsupported: number; median_ms: number | null };
  applications: Record<string, number>;
  documents: Record<string, number>;
  jobs: Record<string, number>;
  errors: { request_id: string; path: string; error_type: string; location: string; at: string }[];
  users: { registered: number; guests: number };
  catalogue: { active: number; central: number; states: Record<string, number>; needs_human_check: number };
  revisions_waiting: number;
  rules_waiting: number;
  system: Record<string, string | boolean | null>;
}

const Stat = ({ label, value, note }: { label: string; value: ReactNode; note?: string }) => (
  <div className="panel" style={{ padding: 16 }}>
    <div className="small muted">{label}</div>
    <div className="num" style={{ fontSize: 28, fontWeight: 640, lineHeight: 1.2 }}>{value}</div>
    {note && <div className="tiny">{note}</div>}
  </div>
);
const Grid = ({ children }: { children: ReactNode }) => <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 14 }}>{children}</div>;

function OverviewTab({ names }: { names: Record<string, string> }) {
  const { date } = useI18n();
  const [days, setDays] = useState(30);
  const load = useLoad<Overview>(`/admin/overview?days=${days}`);
  return (
    <Async load={load} lines={8}>
      {(d) => {
        const total = d.by_day.map((x) => ({ x: x.day, y: Object.entries(x).reduce((n, [k, v]) => (k === "day" ? n : n + Number(v)), 0) }));
        return (
          <div className="stack">
            <div className="row-between"><p className="muted">Counted from real use of this installation. Nobody can be identified here.</p>
              <select className="input" style={{ width: "auto" }} aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))}><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option></select></div>
            <Grid>
              <Stat label="Accounts" value={d.users.registered} note={`plus ${d.users.guests} guest session${d.users.guests === 1 ? "" : "s"}`} />
              <Stat label="Open schemes" value={d.catalogue.active} note={`${d.catalogue.needs_human_check} need a human check`} />
              <Stat label="Changes to review" value={d.revisions_waiting + d.rules_waiting} />
              <Stat label="Assistant answers" value={d.assistant.answers} note={d.assistant.answers ? `${d.assistant.unsupported} declined for lack of evidence, median ${d.assistant.median_ms} ms` : undefined} />
            </Grid>
            <div className="halves">
              <section className="panel stack"><h2>Activity per day</h2>{total.length ? <Columns rows={total} label="Events per day" /> : <p className="muted">Nothing has happened in this period yet.</p>}</section>
              <section className="panel stack"><h2>What people do</h2>{Object.keys(d.events).length ? <Bars rows={Object.entries(d.events).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ key: k, label: k.replace(/_/g, " "), value: v }))} /> : <p className="muted">No events yet.</p>}</section>
              <section className="panel stack"><h2>Eligible results by scheme</h2>{d.schemes.length ? <Bars rows={d.schemes.filter((s) => s.eligible).slice(0, 10).map((s) => ({ key: s.scheme_id, label: shortName(names[s.scheme_id] ?? s.scheme_id), value: s.eligible ?? 0 }))} /> : <p className="muted">Shown once at least three checks have been made. Counts are checks, not people.</p>}</section>
              <section className="panel stack"><h2>System</h2><dl className="small stack-s">{Object.entries(d.system).map(([k, v]) => <div key={k} className="row-between"><dt className="muted">{k}</dt><dd className="mono">{v === null ? "not configured" : String(v)}</dd></div>)}{Object.entries(d.jobs).map(([k, v]) => <div key={k} className="row-between"><dt className="muted">jobs {k}</dt><dd className="num">{v}</dd></div>)}</dl></section>
            </div>
            <section className="panel stack"><h2>Errors</h2>
              {d.errors.length ? <div className="table-wrap"><table><thead><tr><th>When</th><th>Path</th><th>Error</th><th>Location</th><th>Request</th></tr></thead><tbody>{d.errors.map((e) => <tr key={e.request_id}><td>{date(e.at)}</td><td className="mono">{e.path}</td><td>{e.error_type}</td><td className="mono">{e.location}</td><td className="mono">{e.request_id}</td></tr>)}</tbody></table></div> : <p className="muted">No errors recorded.</p>}
            </section>
          </div>
        );
      }}
    </Async>
  );
}

/* ---- schemes ---- */
type Entry = Record<string, any>;
const LISTS = [["benefits", "Benefits"], ["eligibility", "Who can apply (each line becomes clause 3.n)"], ["exclusions", "Who cannot (clause 4.n)"], ["cautions", "Check before applying"], ["steps", "How to apply"], ["aliases", "Other names, including Indian languages"]] as const;
const BLANK: Entry = { scheme_id: "", name: "", level: "central", state: null, status: "active", superseded_by: null, status_note: null, added_on: new Date().toISOString().slice(0, 10), launched_on: null, last_verified_on: new Date().toISOString().slice(0, 10), needs_human_check: true, department: "", categories: [], summary: "", benefits: [], eligibility: [], exclusions: [], cautions: [], documents: [], steps: [], portal: null, apply_url: null, sources: [{ title: "", url: "https://", publisher: "", published_on: null, checked: "unchecked" }], aliases: [] };

function Editor({ start, rule: startRule, onClose, onSaved }: { start: Entry; rule: unknown; onClose: () => void; onSaved: () => void }) {
  const { meta, attempt } = useApp();
  const { t } = useI18n();
  const [e, setE] = useState<Entry>(start);
  const [rule, setRule] = useState(startRule ? JSON.stringify(startRule, null, 2) : "");
  const [notes, setNotes] = useState("");
  const [draft, setDraft] = useState<{ status: string; uncovered_clauses: string[] } | null>(null);
  const set = (k: string, v: unknown) => setE((x) => ({ ...x, [k]: v }));
  const field = (k: string, label: string, props: Record<string, unknown> = {}) => (
    <div className="field"><label htmlFor={`e-${k}`}>{label}</label><input id={`e-${k}`} className="input" value={e[k] ?? ""} onChange={(ev) => set(k, ev.target.value || (props.required ? "" : null))} {...props} /></div>
  );
  const clean = () => ({ ...e, ...Object.fromEntries(LISTS.map(([k]) => [k, e[k].map((x: string) => x.trim()).filter(Boolean)])), state: e.level === "state" ? e.state : null });
  const save = () => attempt(async () => {
    let parsed: unknown = null;
    if (rule.trim() && e.status === "active") {
      try { parsed = JSON.parse(rule); } catch { throw new Error("The rule is not valid JSON."); }
    }
    await post("/admin/revisions", { entry: clean(), rule: parsed, notes: notes || null });
    onSaved();
    onClose();
  }, "Sent for review");
  return (
    <Dialog title={start.scheme_id ? `Edit ${start.scheme_id}` : "Add a scheme"} onClose={onClose} wide>
      <form className="stack" onSubmit={(ev) => { ev.preventDefault(); void save(); }}>
        <div className="halves">
          {!start.scheme_id && field("scheme_id", "Identifier (a-z, 0-9, _)", { required: true, pattern: "[a-z][a-z0-9_]{2,63}" })}
          {field("name", "Name", { required: true })}
          {field("department", "Department", { required: true })}
          {field("summary", "One-sentence summary", { required: true })}
          <div className="field"><label htmlFor="e-level">Run by</label><select id="e-level" className="input" value={e.state ?? "central"} onChange={(ev) => { const v = ev.target.value; setE((x) => ({ ...x, level: v === "central" ? "central" : "state", state: v === "central" ? null : v })); }}><option value="central">Central government</option>{meta?.states.map((s) => <option key={s.id} value={s.id}>{stateName(s.id)}</option>)}</select></div>
          <div className="field"><label htmlFor="e-status">Status</label><select id="e-status" className="input" value={e.status} onChange={(ev) => set("status", ev.target.value)}><option value="active">Open</option><option value="superseded">Replaced</option><option value="inactive">Closed</option></select></div>
          {e.status !== "active" && field("superseded_by", "Replaced by (identifier)")}
          {e.status !== "active" && field("status_note", "What changed")}
          {field("portal", "Official portal (https)", { type: "url" })}
          {field("apply_url", "Application link (https)", { type: "url" })}
          {field("last_verified_on", "Last checked", { type: "date" })}
          {field("launched_on", "Launched on", { type: "date" })}
        </div>
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend className="label">Categories</legend><div className="choices" style={{ marginTop: 6 }}>{meta?.categories.map((c) => <button key={c} type="button" className="choice" style={{ minHeight: 34, fontSize: 14.5 }} aria-pressed={e.categories.includes(c)} onClick={() => set("categories", e.categories.includes(c) ? e.categories.filter((x: string) => x !== c) : [...e.categories, c])}>{t(`c.${c}`)}</button>)}</div></fieldset>
        <div className="halves">{LISTS.map(([k, label]) => <div key={k} className="field"><label htmlFor={`e-${k}`}>{label}</label><textarea id={`e-${k}`} className="input" rows={5} value={e[k].join("\n")} onChange={(ev) => set(k, ev.target.value.split("\n"))} /></div>)}</div>
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend className="label">Papers needed</legend><div className="choices" style={{ marginTop: 6 }}>{Object.entries(meta?.document_kinds ?? {}).map(([k, label]) => <button key={k} type="button" className="choice" style={{ minHeight: 32, fontSize: 13.5 }} aria-pressed={e.documents.includes(k)} onClick={() => set("documents", e.documents.includes(k) ? e.documents.filter((x: string) => x !== k) : [...e.documents, k])}>{label}</button>)}</div></fieldset>
        <div className="stack-s"><span className="label">Sources</span>
          {e.sources.map((s: Entry, i: number) => {
            const put = (k: string, v: unknown) => set("sources", e.sources.map((x: Entry, j: number) => (j === i ? { ...x, [k]: v } : x)));
            return <div key={i} className="row">
              <input className="input" style={{ flex: "2 1 200px" }} required aria-label="Title" placeholder="Title" value={s.title} onChange={(ev) => put("title", ev.target.value)} />
              <input className="input" style={{ flex: "2 1 220px" }} required type="url" aria-label="Address" value={s.url} onChange={(ev) => put("url", ev.target.value)} />
              <input className="input" style={{ flex: "1 1 150px" }} required aria-label="Publisher" placeholder="Publisher" value={s.publisher} onChange={(ev) => put("publisher", ev.target.value)} />
              <select className="input" style={{ flex: "0 0 150px" }} aria-label="How it was checked" value={s.checked} onChange={(ev) => put("checked", ev.target.value)}><option value="full">Read in full</option><option value="extract">Read an extract</option><option value="unchecked">Not read</option></select>
              <button type="button" className="icon-btn" aria-label="Remove source" disabled={e.sources.length === 1} onClick={() => set("sources", e.sources.filter((_: Entry, j: number) => j !== i))}><X size={16} aria-hidden /></button>
            </div>;
          })}
          <button type="button" className="btn ghost sm" style={{ justifySelf: "start" }} onClick={() => set("sources", [...e.sources, { ...BLANK.sources[0] }])}><Plus size={15} aria-hidden /> Add a source</button>
          <label className="check small"><input type="checkbox" checked={e.needs_human_check} onChange={(ev) => set("needs_human_check", ev.target.checked)} />Show the "may be out of date" warning to citizens</label>
        </div>
        {e.status === "active" && (
          <div className="field">
            <div className="row-between"><label htmlFor="e-rule">Eligibility rule (JSON). Every quote must appear in the clause it cites.</label>
              <button type="button" className="btn quiet sm" onClick={async () => { const d = await attempt(() => post<any>("/admin/draft-rule", { entry: clean() })); if (d) { setDraft(d); if (d.rule) setRule(JSON.stringify(d.rule, null, 2)); } }}>Draft from the text</button></div>
            <textarea id="e-rule" className="input mono" rows={12} value={rule} spellCheck={false} onChange={(ev) => setRule(ev.target.value)} />
            {draft && <Note kind={draft.status === "auto_approved" ? "info" : "warn"}>{draft.status === "auto_approved" ? "Every clause is covered by the draft. Please still read it." : draft.status === "failed" ? "No rule could be drafted from this text." : `Check this draft. ${draft.uncovered_clauses.length ? `Clauses without a condition: ${draft.uncovered_clauses.join(", ")}.` : "Some conditions have low confidence."}`}</Note>}
          </div>
        )}
        <div className="field"><label htmlFor="e-notes">Note for the reviewer</label><input id="e-notes" className="input" value={notes} onChange={(ev) => setNotes(ev.target.value)} /></div>
        <button className="btn">Send for review</button>
      </form>
    </Dialog>
  );
}

function SchemesTab({ schemes }: { schemes: SchemeCard[] }) {
  const { attempt } = useApp();
  const { date } = useI18n();
  const [edit, setEdit] = useState<{ entry: Entry; rule: unknown } | null>(null);
  const [q, setQ] = useState("");
  return (
    <div className="stack">
      <div className="row-between"><input className="input" style={{ maxWidth: 320 }} type="search" aria-label="Filter schemes" placeholder="Filter by name" value={q} onChange={(e) => setQ(e.target.value)} /><button className="btn" onClick={() => setEdit({ entry: { ...BLANK }, rule: null })}><Plus size={17} aria-hidden /> Add a scheme</button></div>
      <div className="panel table-wrap"><table><thead><tr><th>Scheme</th><th>Run by</th><th>Status</th><th>Checked</th><th className="num">Conditions</th><th /></tr></thead><tbody>
        {schemes.filter((s) => s.name.toLowerCase().includes(q.toLowerCase())).map((s) => <tr key={s.scheme_id}><td>{s.name}<div className="tiny mono">{s.scheme_id}</div></td><td>{s.state ? stateName(s.state) : "Central"}</td><td>{s.status}{s.needs_human_check && <div className="tiny">needs a human check</div>}</td><td>{date(s.last_verified_on)}</td><td className="num">{s.conditions}</td><td><button className="btn quiet sm" onClick={() => void attempt(async () => setEdit(await get(`/admin/schemes/${s.scheme_id}`)))}>Edit</button></td></tr>)}
      </tbody></table></div>
      {edit && <Editor start={edit.entry} rule={edit.rule} onClose={() => setEdit(null)} onSaved={() => undefined} />}
    </div>
  );
}

/* ---- review ---- */
interface Revision { id: number; scheme_id: string; status: string; entry: Entry; rule: unknown; changes: string[]; notes: string | null; created_at: string }
interface RuleItem { id: number; scheme_id: string; source: string; min_confidence: number | null; rule: unknown; report: { clauses: { field: string; op: string; value: unknown; negated: boolean; section: string; quote: string; confidence: number; accepted: boolean }[]; uncovered_clauses: string[] } | null }

function ReviewTab({ onPublished }: { onPublished: () => void }) {
  const { attempt } = useApp();
  const { date } = useI18n();
  const revisions = useLoad<Revision[]>("/admin/revisions?status=in_review");
  const rules = useLoad<RuleItem[]>("/review");
  const [scheme, setScheme] = useState("");
  const [corpus, setCorpus] = useState("dev");
  const decide = (id: number, action: string) => attempt(async () => { await post(`/admin/revisions/${id}`, { action }); await revisions.reload(); onPublished(); }, action === "publish" ? "Published" : "Rejected");
  const judge = (id: number, action: string) => attempt(async () => { await post(`/review/${id}`, { action }); await rules.reload(); }, action === "approve" ? "Approved" : "Rejected");
  return (
    <div className="stack">
      <h2>Catalogue changes</h2>
      <Async load={revisions}>{(list) => list.length === 0 ? <p className="muted">No changes are waiting.</p> : <ul className="stack">{list.map((r) => (
        <li key={r.id} className="panel stack-s">
          <div className="row-between"><h3>{r.entry.name}</h3><span className="tiny">{date(r.created_at)}</span></div>
          <p className="small">Changes: {r.changes.join(", ") || "rule only"}</p>
          {r.notes && <p className="small muted">{r.notes}</p>}
          <details className="small"><summary>See the proposed text and rule</summary><pre className="mono" style={{ whiteSpace: "pre-wrap", maxHeight: 340, overflow: "auto" }}>{JSON.stringify(Object.fromEntries(r.changes.map((k) => [k, r.entry[k]])), null, 2)}{r.rule ? `\n\n${JSON.stringify(r.rule, null, 2)}` : ""}</pre></details>
          <div className="row"><button className="btn sm" onClick={() => void decide(r.id, "publish")}><Check size={15} aria-hidden /> Publish</button><button className="btn danger sm" onClick={() => void decide(r.id, "reject")}>Reject</button></div>
        </li>))}</ul>}</Async>
      <h2 style={{ marginTop: 12 }}>Compiled rules</h2>
      <form className="row" onSubmit={(e) => { e.preventDefault(); void attempt(async () => { await post("/extract", { scheme_id: scheme, corpus, extractor: "pattern" }); await rules.reload(); }, "Compiled"); }}>
        <input className="input" style={{ width: 220 }} required aria-label="Benchmark scheme identifier" placeholder="Benchmark scheme, e.g. pmjjby" value={scheme} onChange={(e) => setScheme(e.target.value)} />
        <select className="input" style={{ width: 220 }} aria-label="Wording" value={corpus} onChange={(e) => setCorpus(e.target.value)}><option value="dev">Development wording</option><option value="heldout">Held-out wording</option></select>
        <button className="btn quiet">Compile a rule</button>
      </form>
      <Async load={rules}>{(list) => list.length === 0 ? <p className="muted">No compiled rules are waiting.</p> : <ul className="stack">{list.map((r) => (
        <li key={r.id} className="panel stack-s">
          <div className="row-between"><h3 className="mono">{r.scheme_id}</h3><span className="small muted">{r.source}, lowest confidence {r.min_confidence ?? "n/a"}</span></div>
          {r.report && r.report.uncovered_clauses.length > 0 && <Note kind="warn">Clauses without a condition: {r.report.uncovered_clauses.join(", ")}</Note>}
          {r.report && <div className="table-wrap"><table><thead><tr><th>Condition</th><th>Clause</th><th className="num">Confidence</th></tr></thead><tbody>{r.report.clauses.map((c, i) => <tr key={i}><td><span className="mono">{c.negated ? "not " : ""}{c.field} {c.op} {JSON.stringify(c.value)}</span><div className="tiny">{c.quote}</div></td><td>{c.section}</td><td className="num">{c.confidence.toFixed(2)}{!c.accepted && " (low)"}</td></tr>)}</tbody></table></div>}
          <div className="row"><button className="btn sm" onClick={() => void judge(r.id, "approve")}><Check size={15} aria-hidden /> Approve</button><button className="btn danger sm" onClick={() => void judge(r.id, "reject")}>Reject</button></div>
        </li>))}</ul>}</Async>
    </div>
  );
}

/* ---- knowledge base ---- */
interface Ingested { id: number; title: string; version: number; created: boolean; chunks: number; pages: number; parser: string; language: string; warnings: string[]; sample: { section: string; heading: string; page: number | null; text: string }[] }

function SourcesTab({ schemes }: { schemes: SchemeCard[] }) {
  const { attempt, meta, user } = useApp();
  const { date } = useI18n();
  const load = useLoad<{ sources: KBSource[]; indexes: { id: number; model: string; dim: number; status: string; chunks: number }[] }>("/admin/sources");
  const [form, setForm] = useState({ title: "", scheme_id: "", publisher: "", url: "", state: "" });
  const [file, setFile] = useState<File | null>(null);
  const [last, setLast] = useState<Ingested | null>(null);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState<"all" | "draft" | "documents">("documents");
  const [removing, setRemoving] = useState<KBSource | null>(null);
  const details = () => ({ title: form.title, scheme_id: form.scheme_id || null, publisher: form.publisher, url: form.url || null, state: form.state || null });
  const ingest = async (web: boolean) => {
    setBusy(true);
    const out = await attempt(async () => {
      if (web) return post<Ingested>("/admin/sources/fetch", details());
      const data = new FormData();
      data.append("file", file!, file!.name);
      data.append("meta", JSON.stringify(details()));
      return api<Ingested>("POST", "/admin/sources/upload", data);
    });
    setBusy(false);
    if (out) { setLast(out); await load.reload(); }
  };
  const status = (s: KBSource, st: string, reliability?: string) => attempt(async () => { await patch(`/admin/sources/${s.id}`, { status: st, reliability }); await load.reload(); }, "Updated");
  return (
    <div className="stack">
      <section className="panel stack">
        <h2>Add a guideline</h2>
        <p className="small muted">PDF (scans are read with OCR), HTML, text or an image. New material stays a draft, invisible to citizens, until someone marks it as verified.</p>
        <div className="halves">
          <div className="field"><label htmlFor="s-t">Title (optional)</label><input id="s-t" className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
          <div className="field"><label htmlFor="s-s">Scheme</label><select id="s-s" className="input" value={form.scheme_id} onChange={(e) => setForm({ ...form, scheme_id: e.target.value })}><option value="">General, not tied to a scheme</option>{schemes.map((s) => <option key={s.scheme_id} value={s.scheme_id}>{shortName(s.name)}</option>)}</select></div>
          <div className="field"><label htmlFor="s-p">Publisher</label><input id="s-p" className="input" value={form.publisher} onChange={(e) => setForm({ ...form, publisher: e.target.value })} /></div>
          <div className="field"><label htmlFor="s-st">Applies to</label><select id="s-st" className="input" value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })}><option value="">All of India</option>{meta?.states.map((s) => <option key={s.id} value={s.id}>{stateName(s.id)}</option>)}</select></div>
          <div className="field"><label htmlFor="s-u">Official address (.gov.in or .nic.in to fetch)</label><input id="s-u" className="input" type="url" placeholder="https://" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} /></div>
          <div className="field"><label htmlFor="s-f">File</label><input id="s-f" className="input" type="file" accept=".pdf,.html,.htm,.txt,.md,.png,.jpg,.jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
        </div>
        <div className="row"><button className="btn" disabled={!file || busy} onClick={() => void ingest(false)}><Upload size={16} aria-hidden /> Read this file</button><button className="btn quiet" disabled={!form.url || busy || meta?.engine.demo} onClick={() => void ingest(true)}><Globe size={16} aria-hidden /> Fetch the address</button></div>
        {last && <div className="stack-s"><Note>{last.created ? `Stored version ${last.version} of "${last.title}": ${last.chunks} passages from ${last.pages} page(s), read with ${last.parser}.` : "This content is already stored. Nothing changed."}</Note>{last.warnings.map((w) => <Note key={w} kind="warn">{w}</Note>)}<details className="small"><summary>First passages</summary><ul className="list">{last.sample.map((s, i) => <li key={i}><span className="tiny">{s.heading} {s.section} {s.page ? `p. ${s.page}` : ""}</span><p>{s.text}</p></li>)}</ul></details></div>}
      </section>
      <Async load={load} lines={8}>
        {(d) => {
          const docs = d.sources.filter((s) => show === "all" || (show === "draft" ? s.status === "draft" : s.source_type !== "guideline"));
          return <>
            <section className="panel stack">
              <div className="row-between"><h2>Search index</h2>{user?.role === "admin" && <button className="btn quiet sm" onClick={() => void attempt(async () => { await post("/admin/reindex"); await load.reload(); }, "Rebuild started. Search keeps working meanwhile.")}><RefreshCw size={15} aria-hidden /> Rebuild</button>}</div>
              <div className="table-wrap"><table><thead><tr><th>Model</th><th className="num">Dimensions</th><th className="num">Passages</th><th>Status</th></tr></thead><tbody>{d.indexes.slice(0, 5).map((i) => <tr key={i.id}><td className="mono">{i.model}</td><td className="num">{i.dim}</td><td className="num">{i.chunks}</td><td>{i.status}</td></tr>)}</tbody></table></div>
            </section>
            <Tabs label="Sources" value={show} onChange={setShow} tabs={[{ id: "documents", label: "Documents", count: d.sources.filter((s) => s.source_type !== "guideline").length }, { id: "draft", label: "To verify", count: d.sources.filter((s) => s.status === "draft").length }, { id: "all", label: "Everything", count: d.sources.length }]} />
            {docs.length === 0 ? <Empty icon={Upload} title="Nothing here yet" body="Add an official guideline above. The assistant will be able to quote it once it is verified." /> :
              <div className="panel table-wrap"><table><thead><tr><th>Source</th><th className="num">Version</th><th>Status</th><th>Reliability</th><th>Checked</th><th /></tr></thead><tbody>{docs.map((s) => <tr key={s.id}>
                <td>{s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a> : s.title}<div className="tiny">{s.publisher || "No publisher"}, {s.chunks} passages, {s.language}</div></td>
                <td className="num">{s.version}</td><td>{s.status}</td><td>{s.reliability}</td><td>{s.last_verified_on ? date(s.last_verified_on) : "-"}</td>
                <td><div className="row nowrap">{s.status !== "current" && <button className="btn sm" onClick={() => void status(s, "current", "official")}>Verify</button>}{s.status === "current" && s.source_type !== "guideline" && <button className="btn quiet sm" onClick={() => void status(s, "outdated")}>Retire</button>}{user?.role === "admin" && s.source_type !== "guideline" && <button className="icon-btn" aria-label={`Delete ${s.title}`} onClick={() => setRemoving(s)}><Trash2 size={15} aria-hidden /></button>}</div></td>
              </tr>)}</tbody></table></div>}
          </>;
        }}
      </Async>
      {removing && <Confirm title="Delete this source?" body={`${removing.title}. Answers that cited it will keep their quote but lose the link.`} action="Delete" onClose={() => setRemoving(null)} onConfirm={() => void attempt(async () => { await del(`/admin/sources/${removing.id}`); await load.reload(); })} />}
    </div>
  );
}

/* ---- retrieval lab ---- */
interface Lab { supported: boolean; engine: Record<string, string>; timings_ms: Record<string, number>; language: string; scheme_ids: string[]; concepts: string[]; hits: { chunk_id: number; scheme_id: string | null; section: string; heading: string; text: string; score: number; ranks: Record<string, number>; source: KBSource }[] }

function LabTab() {
  const { attempt } = useApp();
  const [q, setQ] = useState("widow pension age limit");
  const [on, setOn] = useState({ dense: true, sparse: true, expand: true, rerank: true, include_drafts: false });
  const [out, setOut] = useState<Lab | null>(null);
  const labels = { dense: "Meaning search", sparse: "Word search", expand: "Translate and expand", rerank: "Rerank", include_drafts: "Include drafts" };
  return (
    <div className="stack">
      <form className="panel stack" onSubmit={(e) => { e.preventDefault(); void attempt(async () => setOut(await post<Lab>("/admin/retrieval-test", { query: q, ...on }))); }}>
        <div className="row nowrap"><input className="input" aria-label="Query" value={q} onChange={(e) => setQ(e.target.value)} required maxLength={400} /><button className="btn"><FlaskConical size={16} aria-hidden /> Run</button></div>
        <div className="row" style={{ gap: 18 }}>{(Object.keys(labels) as (keyof typeof on)[]).map((k) => <label key={k} className="check small"><input type="checkbox" checked={on[k]} onChange={(e) => setOn({ ...on, [k]: e.target.checked })} />{labels[k]}</label>)}</div>
      </form>
      {out && <>
        <div className="panel stack-s small">
          <div className="row-between"><span>{out.supported ? "Strong enough to answer from" : "Too weak: the assistant would decline"}</span><span className="mono">{Object.values(out.engine).join(" + ")}</span></div>
          <div className="row-between"><span>Language {out.language}. Schemes named: {out.scheme_ids.join(", ") || "none"}. Concepts: {out.concepts.join(", ") || "none"}.</span></div>
          <Bars unit=" ms" rows={Object.entries(out.timings_ms).filter(([k]) => k !== "total").map(([k, v]) => ({ key: k, label: k, value: Math.round(v * 10) / 10 }))} />
        </div>
        <div className="panel table-wrap"><table><thead><tr><th>Passage</th><th className="num">Meaning</th><th className="num">Words</th><th className="num">Fused</th><th className="num">Final</th><th className="num">Score</th></tr></thead><tbody>{out.hits.map((h) => <tr key={h.chunk_id}><td><b className="mono small">{h.scheme_id} {h.section}</b> <span className="tiny">{h.heading}, {h.source.status}</span><div className="small">{h.text}</div></td><td className="num">{h.ranks.dense ?? "-"}</td><td className="num">{h.ranks.sparse ?? "-"}</td><td className="num">{h.ranks.fused ?? "-"}</td><td className="num">{h.ranks.reranked ?? "-"}</td><td className="num">{h.score.toFixed(3)}</td></tr>)}</tbody></table></div>
      </>}
    </div>
  );
}

/* ---- people ---- */
function AccessTab() {
  const { attempt, user } = useApp();
  const { date } = useI18n();
  const users = useLoad<{ id: string; email: string; name: string; role: string; created_at: string }[]>("/admin/users");
  const log = useLoad<{ id: number; action: string; actor: string | null; target: string | null; at: string }[]>("/admin/security-events");
  return (
    <div className="stack">
      <h2>People</h2>
      <Async load={users}>{(list) => list.length === 0 ? <p className="muted">No registered accounts yet.</p> : <div className="panel table-wrap"><table><thead><tr><th>Account</th><th>Since</th><th>Role</th></tr></thead><tbody>{list.map((u) => <tr key={u.id}><td>{u.name || "-"}<div className="tiny">{u.email}</div></td><td>{date(u.created_at)}</td><td><select className="input" style={{ width: 150 }} aria-label={`Role of ${u.email}`} disabled={u.id === user?.id} value={u.role} onChange={(e) => void attempt(async () => { await patch(`/admin/users/${u.id}`, { role: e.target.value }); await users.reload(); }, "Role changed")}><option value="citizen">Citizen</option><option value="reviewer">Reviewer</option><option value="admin">Administrator</option></select></td></tr>)}</tbody></table></div>}</Async>
      <h2>Security log</h2>
      <Async load={log}>{(list) => list.length === 0 ? <p className="muted">Nothing recorded yet.</p> : <div className="panel table-wrap"><table><thead><tr><th>When</th><th>Action</th><th>By</th><th>Target</th></tr></thead><tbody>{list.map((e) => <tr key={e.id}><td>{date(e.at)}</td><td>{e.action.replace(/_/g, " ")}</td><td className="mono">{e.actor?.slice(0, 8) ?? "-"}</td><td className="mono">{e.target ?? "-"}</td></tr>)}</tbody></table></div>}</Async>
    </div>
  );
}

const TABS = [["overview", "Overview"], ["schemes", "Schemes"], ["review", "Review"], ["sources", "Knowledge base"], ["lab", "Retrieval lab"], ["benchmarks", "Benchmarks"], ["access", "Access"]] as const;
type Tab = (typeof TABS)[number][0];

export default function Admin() {
  const { tab = "overview" } = useParams();
  const navigate = useNavigate();
  const { user } = useApp();
  const catalog = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  if (user?.role !== "admin" && user?.role !== "reviewer") return <div className="page"><Empty icon={X} title="Administrators only" body="Sign in with an administrator or reviewer account to open the console." /></div>;
  const tabs = TABS.filter(([id]) => id !== "access" || user.role === "admin").map(([id, label]) => ({ id, label }));
  const schemes = catalog.data?.schemes ?? [];
  const names = Object.fromEntries(schemes.map((s) => [s.scheme_id, s.name]));
  return (
    <div className="page" lang="en">
      <h1>Administration</h1>
      <Tabs label="Administration" value={tab as Tab} onChange={(t) => navigate(`/admin/${t}`)} tabs={tabs} />
      {tab === "overview" && <OverviewTab names={names} />}
      {tab === "schemes" && <SchemesTab schemes={schemes} />}
      {tab === "review" && <ReviewTab onPublished={() => void catalog.reload()} />}
      {tab === "sources" && <SourcesTab schemes={schemes} />}
      {tab === "lab" && <LabTab />}
      {tab === "benchmarks" && <Benchmarks />}
      {tab === "access" && user.role === "admin" && <AccessTab />}
    </div>
  );
}
