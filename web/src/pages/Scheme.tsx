import { ArrowUpRight, FileCheck2, FileText, MessageSquareText } from "lucide-react";
import { Link, useParams } from "react-router";
import { CatalogCard, ConditionList, Origin, shortName, TrackButton } from "../components/scheme";
import { Async, Bridge, Note, Verdict } from "../components/ui";
import { useI18n } from "../lib/i18n";
import { useLoad } from "../lib/store";
import type { SchemeCard, SchemeDetail } from "../lib/types";

export function SchemePage() {
  const { id } = useParams();
  const { t, date } = useI18n();
  const load = useLoad<SchemeDetail>(`/catalog/${id}`);
  const all = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  const names = Object.fromEntries((all.data?.schemes ?? []).map((s) => [s.scheme_id, s.name]));
  return (
    <div className="page">
      <Async load={load} lines={10}>
        {(s) => {
          const e = s.evaluation;
          const answered = e?.conditions.some((c) => c.observed !== null);
          const spans = answered ? e!.conditions : s.blank_conditions;
          const have = new Set(e?.documents.filter((d) => d.have).map((d) => d.kind));
          return (
            <>
              <div className="stack-s">
                <div className="row dot-sep small muted"><Origin level={s.level} state={s.state} /><span lang="en">{s.department}</span></div>
                <h1 lang="en">{s.name}</h1>
                <p className="muted" style={{ fontSize: 18, maxWidth: "68ch" }} lang="en">{s.summary}</p>
              </div>
              {s.status !== "active" && (
                <Note kind="warn">
                  <span lang="en">{s.status_note}</span>{" "}
                  {s.superseded_by && <Link to={`/schemes/${s.superseded_by}`}>{t("card.replaced", { name: shortName(names[s.superseded_by] ?? s.superseded_by) })}</Link>}
                </Note>
              )}
              <div className="split">
                <div className="stack">
                  {s.rule_digest && (
                    <section className="panel stack">
                      <div className="row-between">
                        <h2>{answered ? t("scheme.your_result") : t("scheme.who")}</h2>
                        {answered && <Verdict group={e!.group} />}
                      </div>
                      <Bridge big spans={spans} />
                      <ConditionList items={spans} />
                      <div className="row">
                        {e && e.missing_fields.length > 0 && <Link className="btn" to="/start">{t(answered ? "scheme.answer_missing" : "land.cta")}</Link>}
                        {answered && <Link className="btn quiet" to={`/explain?scheme=${s.scheme_id}`}>{t("nav.explain")}</Link>}
                      </div>
                    </section>
                  )}
                  <section className="panel stack">
                    <h2>{t("scheme.benefits")}</h2>
                    <ul className="stack-s" lang="en">{s.benefits.map((x) => <li key={x}>{x}</li>)}</ul>
                  </section>
                  {(s.eligibility.length > 0 || s.exclusions.length > 0) && (
                    <section className="panel stack">
                      <h2>{t("scheme.who")}</h2>
                      <ol className="stack-s" lang="en">{s.eligibility.map((x, i) => <li key={x} className="row nowrap" style={{ alignItems: "baseline" }}><span className="tiny num" style={{ flex: "0 0 28px" }}>3.{i + 1}</span><span>{x}</span></li>)}</ol>
                      {s.exclusions.length > 0 && <>
                        <h3>{t("scheme.excluded")}</h3>
                        <ol className="stack-s" lang="en">{s.exclusions.map((x, i) => <li key={x} className="row nowrap" style={{ alignItems: "baseline" }}><span className="tiny num" style={{ flex: "0 0 28px" }}>4.{i + 1}</span><span>{x}</span></li>)}</ol>
                      </>}
                      <p className="tiny">{t("common.original")}</p>
                    </section>
                  )}
                  {s.steps.length > 0 && (
                    <section className="panel stack" id="apply">
                      <h2>{t("scheme.steps")}</h2>
                      <ol className="stack-s" lang="en">{s.steps.map((x, i) => <li key={x} className="row nowrap" style={{ alignItems: "baseline" }}><b className="num" style={{ flex: "0 0 22px", color: "var(--brand)" }}>{i + 1}</b><span>{x}</span></li>)}</ol>
                      {s.apply_url ? (
                        <a className="btn" style={{ justifySelf: "start" }} href={s.apply_url} target="_blank" rel="noopener noreferrer">{t("scheme.portal")} <ArrowUpRight size={17} aria-hidden /></a>
                      ) : s.status === "active" ? <p className="small muted">{t("scheme.no_portal")}</p> : null}
                      <p className="tiny">{t("scheme.not_apply")}</p>
                    </section>
                  )}
                </div>
                <aside className="stack">
                  <div className="stack-s">
                    {s.status === "active" && <TrackButton schemeId={s.scheme_id} />}
                    <Link className="btn quiet" to={`/assistant?scheme=${s.scheme_id}`}><MessageSquareText size={16} aria-hidden /> {t("scheme.ask")}</Link>
                  </div>
                  {s.cautions.length > 0 && (
                    <section className="panel stack-s">
                      <h2>{t("scheme.cautions")}</h2>
                      <ul className="list small" lang="en">{s.cautions.map((x) => <li key={x}>{x}</li>)}</ul>
                    </section>
                  )}
                  {s.documents.length > 0 && (
                    <section className="panel stack-s">
                      <h2>{t("scheme.documents")}</h2>
                      <ul className="stack-s small">
                        {s.documents.map((d) => (
                          <li key={d} className="row nowrap">{have.has(d) ? <FileCheck2 size={17} color="var(--yes)" aria-label={t("docs.s.confirmed")} /> : <FileText size={17} color="var(--ink-3)" aria-hidden />}{t(`k.${d}`)}</li>
                        ))}
                      </ul>
                    </section>
                  )}
                  <section className="panel stack-s">
                    <h2>{t("scheme.sources")}</h2>
                    <ul className="list small">
                      {s.sources.map((x) => (
                        <li key={x.url}>
                          <a href={x.url} target="_blank" rel="noopener noreferrer" lang="en">{x.title}</a>
                          <div className="tiny" lang="en">{x.publisher}{x.published_on && `, ${date(x.published_on)}`}</div>
                        </li>
                      ))}
                      {s.documents_in_kb.filter((x) => x.status === "current").map((x) => (
                        <li key={x.id} lang="en">{x.url ? <a href={x.url} target="_blank" rel="noopener noreferrer">{x.title}</a> : x.title}<div className="tiny">{x.publisher}</div></li>
                      ))}
                    </ul>
                    <p className="tiny">{t("scheme.checked", { date: date(s.last_verified_on) })}</p>
                    {s.needs_human_check && <Note kind="warn">{t("card.check")}</Note>}
                  </section>
                </aside>
              </div>
              {s.related.length > 0 && (
                <section className="stack">
                  <h2>{t("scheme.related")}</h2>
                  <div className="cards">{s.related.map((x) => <CatalogCard key={x.scheme_id} s={x} />)}</div>
                </section>
              )}
            </>
          );
        }}
      </Async>
    </div>
  );
}
