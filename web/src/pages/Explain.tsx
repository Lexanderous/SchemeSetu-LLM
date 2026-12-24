import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Bars, OutcomeBar } from "../components/charts";
import { shortName, Tree } from "../components/scheme";
import { Async, Bridge, Note, Tabs, Verdict } from "../components/ui";
import { post } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Group, Recommendations, SchemeDetail } from "../lib/types";
import { NoAnswersYet, useResults } from "./Results";

function OneScheme({ id, weights }: { id: string; weights: Record<string, number> }) {
  const { t, date } = useI18n();
  const { attempt, meta } = useApp();
  const load = useLoad<SchemeDetail>(`/catalog/${id}`);
  const [view, setView] = useState<"simple" | "technical">("simple");
  const [check, setCheck] = useState<{ valid: boolean; reason: string; issued_by_this_server: boolean } | null>(null);
  return (
    <Async load={load} lines={8}>
      {(s) => {
        const e = s.evaluation;
        if (!e) return <Note kind="warn"><span lang="en">{s.status_note}</span></Note>;
        const technical = view === "technical";
        return (
          <div className="split">
            <section className="panel stack">
              <div className="row-between"><h2 lang="en">{shortName(s.name)}</h2><Verdict group={e.group} /></div>
              <Bridge big spans={e.conditions} />
              <div className="row-between"><h3>{t("ex.tree")}</h3>
                <div className="choices" role="radiogroup" aria-label={t("ex.tree")}>{(["simple", "technical"] as const).map((v) => <button key={v} role="radio" aria-checked={view === v} className="choice" style={{ minHeight: 34, fontSize: 14.5 }} onClick={() => setView(v)}>{t(`ex.${v}`)}</button>)}</div>
              </div>
              <Tree key={view} node={e.trace} technical={technical} />
            </section>
            <aside className="stack">
              <section className="panel stack">
                <h2>{t("ex.ranking")}</h2>
                <Bars max={1} rows={Object.entries(e.factors).map(([k, v]) => ({ key: k, label: t(`w.${k}`), value: v, note: `weight ${weights[k]}` }))} />
                <p className="tiny" lang="en">Order score {e.score.toFixed(3)}: each bar times its weight ({Object.values(weights).join(", ")}). It only sorts the list. It never changes who qualifies.</p>
                {e.matched_categories.length > 0 && <p className="small">{e.matched_categories.map((m) => `${t(`c.${m.category}`)} (${t(`f.${m.because}`)})`).join(", ")}</p>}
              </section>
              <section className="panel stack-s">
                <h2>{t("scheme.sources")}</h2>
                <a href={e.source.url} target="_blank" rel="noopener noreferrer" className="small" lang="en">{e.source.title}</a>
                <span className="tiny">{t("scheme.checked", { date: date(s.last_verified_on) })}</span>
              </section>
              {technical && (
                <section className="panel stack-s" lang="en">
                  <h2>Reproduce this result</h2>
                  <dl className="small stack-s">
                    <div className="row-between"><dt className="muted">Decided by</dt><dd>Three-valued rule engine, no AI</dd></div>
                    <div className="row-between"><dt className="muted">Rule version</dt><dd className="mono">{e.rule_digest}</dd></div>
                    <div className="row-between"><dt className="muted">Catalogue revision</dt><dd className="num">{s.revision}</dd></div>
                    <div className="row-between"><dt className="muted">Search models</dt><dd className="mono">{meta?.engine.embedder}, {meta?.engine.reranker}</dd></div>
                    <div className="row-between"><dt className="muted">Language model</dt><dd className="mono">{meta?.engine.llm ?? "not configured"}</dd></div>
                  </dl>
                  <pre className="mono" style={{ background: "var(--sunken)", padding: 12, borderRadius: 6, overflowX: "auto", margin: 0, whiteSpace: "pre-wrap" }}>{JSON.stringify(e.certificate, null, 1)}</pre>
                  <button className="btn quiet sm" onClick={async () => setCheck((await attempt(() => post("/certificates/verify", { certificate: e.certificate }))) ?? null)}><ShieldCheck size={16} aria-hidden /> {t("ex.verify")}</button>
                  {check && <Note kind={check.valid ? "info" : "bad"}>{check.valid ? "The engine reached the same verdict from the same facts, and this server signed it." : check.reason}</Note>}
                </section>
              )}
            </aside>
          </div>
        );
      }}
    </Async>
  );
}

function Overview({ d }: { d: Recommendations }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const a = d.analytics;
  const go = (g: Group) => navigate(`/results?view=${g}`);
  return (
    <div className="stack">
      <section className="panel stack"><h2>{t("ex.overview")}</h2><OutcomeBar counts={a.groups} onPick={go} /></section>
      <div className="halves">
        {a.missing_fields.length > 0 && <section className="panel stack"><h2>{t("ex.common_missing")}</h2><Bars rows={a.missing_fields.map((x) => ({ key: x.field, label: t(`f.${x.field}`), value: x.schemes }))} /><Link className="small" to="/start">{t("scheme.answer_missing")}</Link></section>}
        {a.failed_fields.length > 0 && <section className="panel stack"><h2>{t("ex.common_failed")}</h2><Bars rows={a.failed_fields.map((x) => ({ key: x.field, label: t(`f.${x.field}`), value: x.schemes }))} /></section>}
        {a.categories.length > 0 && <section className="panel stack"><h2>{t("ex.by_category")}</h2><Bars rows={a.categories.map((x) => ({ key: x.category, label: t(`c.${x.category}`), value: x.schemes }))} /></section>}
        {a.documents.needed > 0 && <section className="panel stack"><h2>{t("w.readiness")}</h2><p>{t("app.collected", { done: a.documents.have, total: a.documents.needed })}</p><div className="meter"><i style={{ width: `${(100 * a.documents.have) / a.documents.needed}%` }} /></div><Link className="small" to="/documents">{t("docs.title")}</Link></section>}
      </div>
    </div>
  );
}

export function Explain() {
  const { t } = useI18n();
  const { user, load } = useResults();
  const [params, setParams] = useSearchParams();
  const id = params.get("scheme");
  if (!user || (load.data && load.data.facts_used.length === 0)) return <div className="page"><NoAnswersYet /></div>;
  return (
    <div className="page">
      <h1>{t("nav.explain")}</h1>
      <Async load={load} lines={8}>
        {(d) => {
          const current = id ?? d.results[0].scheme_id;
          return (
            <>
              <Tabs label={t("nav.explain")} value={id ? "one" : "all"} onChange={(v) => setParams(v === "one" ? { scheme: current } : {}, { replace: true })} tabs={[{ id: "all", label: t("ex.overview") }, { id: "one", label: t("ex.pick") }]} />
              {id ? (
                <>
                  <div className="field" style={{ maxWidth: 560 }}>
                    <label htmlFor="pick">{t("ex.pick")}</label>
                    <select id="pick" className="input" value={current} onChange={(e) => setParams({ scheme: e.target.value }, { replace: true })}>
                      {(["eligible", "needs_info", "not_eligible"] as Group[]).map((g) => <optgroup key={g} label={t(`group.${g}`)}>{d.results.filter((r) => r.group === g).map((r) => <option key={r.scheme_id} value={r.scheme_id}>{shortName(r.name)}</option>)}</optgroup>)}
                    </select>
                  </div>
                  <OneScheme key={current} id={current} weights={d.weights} />
                </>
              ) : <Overview d={d} />}
            </>
          );
        }}
      </Async>
    </div>
  );
}
