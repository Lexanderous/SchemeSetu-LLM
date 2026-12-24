import { ArrowUpRight, CalendarPlus, ClipboardList, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Async, Confirm, Empty, Note } from "../components/ui";
import { del, patch, post } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Application, SchemeCard, SchemeDetail } from "../lib/types";
import { Stages } from "./Dashboard";

const STATUSES = ["interested", "preparing_documents", "ready_to_apply", "submitted", "under_review", "more_info_required", "approved", "rejected"];

export function Applications() {
  const { t, date } = useI18n();
  const { user } = useApp();
  const load = useLoad<Application[]>(user ? "/applications" : null);
  const catalog = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  const [filter, setFilter] = useState("");
  const name = (id: string) => catalog.data?.schemes.find((s) => s.scheme_id === id)?.name ?? "";
  const empty = <Empty icon={ClipboardList} title={t("app.empty_title")} body={t("app.empty_body")}><Link className="btn" to={user ? "/results" : "/schemes"}>{t(user ? "nav.results" : "land.browse")}</Link></Empty>;
  return (
    <div className="page">
      <div className="page-head"><div><h1>{t("app.title")}</h1><p>{t("app.note")}</p></div></div>
      {!user ? empty : (
        <Async load={load}>
          {(apps) => {
            const used = STATUSES.filter((s) => apps.some((a) => a.status === s));
            const shown = apps.filter((a) => !filter || a.status === filter);
            return apps.length === 0 ? empty : (
              <>
                {used.length > 1 && <div className="choices">{["", ...used].map((s) => <button key={s} className="choice" style={{ minHeight: 34, fontSize: 14.5 }} aria-pressed={filter === s} onClick={() => setFilter(s)}>{s ? t(`app.s.${s}`) : t("disc.any")}</button>)}</div>}
                <div className="cards">
                  {shown.map((a) => {
                    const done = a.checklist.filter((i) => i.done).length;
                    return (
                      <article key={a.id} className="card">
                        <div className="stack-s"><span className="tag">{t(`app.s.${a.status}`)}</span><h3><Link to={`/applications/${a.id}`} lang="en">{name(a.scheme_id)}</Link></h3></div>
                        <div className="small muted">{t("app.collected", { done, total: a.checklist.length })}</div>
                        <div className="stack-s"><Stages status={a.status} /><span className="tiny">{date(a.updated_at)}</span></div>
                      </article>
                    );
                  })}
                </div>
              </>
            );
          }}
        </Async>
      )}
    </div>
  );
}

export function ApplicationPage() {
  const { id } = useParams();
  const { t, date } = useI18n();
  const { attempt } = useApp();
  const navigate = useNavigate();
  const load = useLoad<Application>(`/applications/${id}`);
  const scheme = useLoad<SchemeDetail>(load.data ? `/catalog/${load.data.scheme_id}` : null);
  const [status, setStatus] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [reference, setReference] = useState<string | null>(null);
  const [memo, setMemo] = useState("");
  const [reminder, setReminder] = useState({ title: "", due_on: "" });
  const [removing, setRemoving] = useState(false);
  const run = async (fn: () => Promise<Application>, done?: string) => {
    const out = await attempt(fn, done);
    if (out) load.setData(out);
    return Boolean(out);
  };
  return (
    <div className="page">
      <Async load={load} lines={9}>
        {(a) => {
          const s = scheme.data;
          const done = a.checklist.filter((i) => i.done).length;
          return (
            <>
              <div className="stack-s">
                <Link to="/applications" className="small">{t("app.title")}</Link>
                <div className="page-head">
                  <h1 lang="en">{s?.name ?? a.scheme_id}</h1>
                  <button className="btn danger sm" onClick={() => setRemoving(true)}><Trash2 size={15} aria-hidden /> {t("app.stop")}</button>
                </div>
              </div>
              <div className="panel stack">
                <div className="row-between"><strong>{t(`app.s.${a.status}`)}</strong>{a.reference && <span className="small">{t("app.reference")}: <span className="mono">{a.reference}</span></span>}</div>
                <Stages status={a.status} />
                <Note>{t("app.note")}</Note>
              </div>
              <div className="split">
                <div className="stack">
                  <section className="panel stack">
                    <div className="row-between"><h2>{t("app.checklist")}</h2><span className="small muted">{t("app.collected", { done, total: a.checklist.length })}</span></div>
                    <div className="meter"><i style={{ width: `${a.checklist.length ? (100 * done) / a.checklist.length : 0}%` }} /></div>
                    <ul className="stack-s">
                      {a.checklist.map((i) => (
                        <li key={i.id}><label className="check"><input type="checkbox" checked={i.done} onChange={(e) => {
                          const done = e.target.checked;
                          load.setData({ ...a, checklist: a.checklist.map((x) => (x.id === i.id ? { ...x, done } : x)) }); // tick at once
                          void run(() => patch(`/applications/${a.id}/checklist/${i.id}`, { done })).then((ok) => ok || load.setData(a));
                        }} />{t(`k.${i.kind}`)}</label></li>
                      ))}
                    </ul>
                    <Link className="small" to="/documents">{t("docs.title")}</Link>
                  </section>
                  <section className="panel stack">
                    <h2>{t("app.timeline")}</h2>
                    <ol className="timeline">
                      {[...a.events].reverse().map((e) => (
                        <li key={e.id}><span className={`pt ${e.kind === "status" ? "" : "soft"}`} /><div>
                          <div>{e.kind === "status" ? <strong>{t(`app.s.${e.status}`)}</strong> : e.kind === "document" ? <>{t("docs.s.confirmed")}: {e.note}</> : e.note}</div>
                          {e.kind === "status" && e.note && <p className="small">{e.note}</p>}
                          <span className="tiny">{date(e.at)}</span>
                        </div></li>
                      ))}
                    </ol>
                    <form className="row nowrap" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/applications/${a.id}/notes`, { note: memo }))) setMemo(""); }}>
                      <input className="input" aria-label={t("app.add_note")} placeholder={t("app.add_note")} value={memo} maxLength={1000} onChange={(e) => setMemo(e.target.value)} />
                      <button className="btn quiet" disabled={!memo.trim()}>{t("common.save")}</button>
                    </form>
                  </section>
                </div>
                <div className="stack">
                  <form className="panel stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => patch(`/applications/${a.id}`, { status: status ?? a.status, note: note.trim() || null, reference }), t("prof.saved"))) { setNote(""); setStatus(null); setReference(null); } }}>
                    <h2>{t("app.update")}</h2>
                    <div className="field"><label htmlFor="st">{t("app.status")}</label><select id="st" className="input" value={status ?? a.status} onChange={(e) => setStatus(e.target.value)}>{STATUSES.map((x) => <option key={x} value={x}>{t(`app.s.${x}`)}</option>)}</select></div>
                    <div className="field"><label htmlFor="ref">{t("app.reference")}</label><input id="ref" className="input" maxLength={80} value={reference ?? a.reference ?? ""} onChange={(e) => setReference(e.target.value)} /></div>
                    <div className="field"><label htmlFor="nt">{t("app.add_note")}</label><textarea id="nt" className="input" value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></div>
                    <button className="btn" disabled={status === null && reference === null && !note.trim()}>{t("common.save")}</button>
                  </form>
                  <section className="panel stack">
                    <h2>{t("dash.reminders")}</h2>
                    {a.reminders.length > 0 && <ul className="stack-s">{a.reminders.map((r) => (
                      <li key={r.id} className="row-between nowrap">
                        <label className="check"><input type="checkbox" checked={r.done} onChange={(e) => {
                          const done = e.target.checked;
                          load.setData({ ...a, reminders: a.reminders.map((x) => (x.id === r.id ? { ...x, done } : x)) });
                          void attempt(() => patch(`/reminders/${r.id}`, { done })).then(() => load.reload());
                        }} /><span>{r.title}<span className="tiny" style={{ display: "block", color: r.urgency === "overdue" && !r.done ? "var(--no)" : undefined }}>{date(r.due_on)}</span></span></label>
                        <button className="icon-btn" aria-label={`${t("common.delete")}: ${r.title}`} onClick={() => void attempt(async () => { await del(`/reminders/${r.id}`); await load.reload(); })}><Trash2 size={15} aria-hidden /></button>
                      </li>
                    ))}</ul>}
                    <form className="stack-s" onSubmit={async (e) => { e.preventDefault(); if (await attempt(async () => { await post("/reminders", { ...reminder, application_id: a.id }); await load.reload(); return true; })) setReminder({ title: "", due_on: "" }); }}>
                      <input className="input" required aria-label={t("app.add_reminder")} placeholder={t("app.add_reminder")} maxLength={200} value={reminder.title} onChange={(e) => setReminder({ ...reminder, title: e.target.value })} />
                      <div className="row nowrap"><input className="input" required type="date" aria-label={t("app.due")} value={reminder.due_on} onChange={(e) => setReminder({ ...reminder, due_on: e.target.value })} /><button className="btn quiet" aria-label={t("app.add_reminder")}><CalendarPlus size={17} aria-hidden /></button></div>
                    </form>
                  </section>
                  {s && (
                    <section className="panel stack-s">
                      <h2>{t("scheme.steps")}</h2>
                      <ol className="stack-s small" lang="en">{s.steps.map((x, i) => <li key={x}><b className="num">{i + 1}.</b> {x}</li>)}</ol>
                      {s.apply_url && <a className="btn quiet" href={s.apply_url} target="_blank" rel="noopener noreferrer">{t("scheme.portal")} <ArrowUpRight size={16} aria-hidden /></a>}
                      <p className="tiny">{t("scheme.department")}: <span lang="en">{s.department}</span></p>
                      <Link className="small" to={`/schemes/${s.scheme_id}`}>{t("scheme.who")}</Link>
                    </section>
                  )}
                </div>
              </div>
              {removing && <Confirm title={t("app.stop")} body={t("app.stop_q")} action={t("app.stop")} onClose={() => setRemoving(false)} onConfirm={() => void attempt(async () => { await del(`/applications/${a.id}`); navigate("/applications"); })} />}
            </>
          );
        }}
      </Async>
    </div>
  );
}
