import { AlarmClock, ArrowRight } from "lucide-react";
import { Link } from "react-router";
import { ResultCard, shortName } from "../components/scheme";
import { Async } from "../components/ui";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Application, Group, Profile, Reminder, Result, SchemeCard } from "../lib/types";
import { NoAnswersYet } from "./Results";

interface DashboardData {
  profile: Profile;
  counts: Record<Group, number>;
  top: Result[];
  almost: Result[];
  missing_documents: { kind: string; label: string; schemes: string[] }[];
  applications: Application[];
  documents: { total: number; review: number };
  reminders: Reminder[];
  activity: { kind: string; status: string | null; note: string | null; at: string; scheme_id: string | null }[];
}

export const STAGES = ["interested", "preparing_documents", "ready_to_apply", "submitted", "under_review", "approved"];

export function Stages({ status }: { status: string }) {
  const { t } = useI18n();
  const at = status === "rejected" ? 5 : status === "more_info_required" ? 4 : STAGES.indexOf(status);
  return (
    <div className={`stages ${status}`} role="img" aria-label={t(`app.s.${status}`)}>
      {STAGES.map((s, i) => <span key={s} className={i <= at ? "done" : ""} />)}
    </div>
  );
}

export function Dashboard() {
  const { t, date } = useI18n();
  const { user } = useApp();
  const load = useLoad<DashboardData>(user ? "/dashboard" : null);
  const catalog = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  const nameOf = (id: string | null) => shortName(catalog.data?.schemes.find((s) => s.scheme_id === id)?.name ?? "");
  if (!user) return <div className="page"><NoAnswersYet /></div>;
  return (
    <div className="page">
      <Async load={load} lines={8}>
        {(d) => {
          const { known, total } = d.profile.completion;
          if (Object.keys(d.profile.facts).length === 0 && d.applications.length === 0 && d.documents.total === 0) return <NoAnswersYet />;
          return (
            <>
              <div className="page-head">
                <h1>{user.name ? t("dash.hello", { name: user.name }) : t("dash.welcome")}</h1>
              </div>
              <div className="panel split" style={{ alignItems: "center" }}>
                <div className="tally">
                  {(["eligible", "needs_info", "not_eligible"] as Group[]).map((g) => (
                    <Link key={g} to={`/results?view=${g}`} style={{ color: "inherit", textDecoration: "none" }}>
                      <div><b>{d.counts[g]}</b><span className="muted small">{t(`group.${g}`)}</span></div>
                    </Link>
                  ))}
                </div>
                <div className="stack-s">
                  <span className="small">{t("dash.complete", { known, total })}</span>
                  <div className="meter"><i style={{ width: `${(100 * known) / total}%` }} /></div>
                  {d.profile.next_question && <Link className="small" to="/start">{t("dash.continue")} <ArrowRight size={14} aria-hidden style={{ verticalAlign: -2 }} /></Link>}
                </div>
              </div>
              {d.documents.review > 0 && (
                <Link className="note warn" to="/documents" style={{ textDecoration: "none" }}>{t("docs.review")} ({d.documents.review}) <ArrowRight size={16} aria-hidden /></Link>
              )}
              {d.top.length > 0 && (
                <section className="stack">
                  <div className="row-between"><h2>{t("dash.top")}</h2><Link className="small" to="/results">{t("start.see")}</Link></div>
                  <div className="cards">{d.top.slice(0, 3).map((r) => <ResultCard key={r.scheme_id} r={r} />)}</div>
                </section>
              )}
              <div className="halves">
                {d.almost.length > 0 && (
                  <section className="panel">
                    <header><h2>{t("dash.almost")}</h2></header>
                    <ul className="list">
                      {d.almost.map((r) => (
                        <li key={r.scheme_id}>
                          <Link to={`/schemes/${r.scheme_id}`} lang="en">{shortName(r.name)}</Link>
                          <div className="tiny">{t("card.missing", { fields: r.missing_fields.map((f) => t(`f.${f}`)).join(", ") })}</div>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {d.missing_documents.length > 0 && (
                  <section className="panel">
                    <header><h2>{t("dash.missing_docs")}</h2><Link className="small" to="/documents">{t("nav.documents")}</Link></header>
                    <ul className="list">
                      {d.missing_documents.slice(0, 6).map((m) => (
                        <li key={m.kind} className="row-between"><span>{t(`k.${m.kind}`)}</span><span className="tiny">{t(m.schemes.length === 1 ? "dash.for_scheme" : "dash.for_schemes", { n: m.schemes.length })}</span></li>
                      ))}
                    </ul>
                  </section>
                )}
                {d.applications.length > 0 && (
                  <section className="panel">
                    <header><h2>{t("dash.apps")}</h2><Link className="small" to="/applications">{t("nav.applications")}</Link></header>
                    <ul className="list">
                      {d.applications.slice(0, 5).map((a) => (
                        <li key={a.id} className="stack-s">
                          <div className="row-between"><Link to={`/applications/${a.id}`} lang="en">{nameOf(a.scheme_id)}</Link><span className="tiny">{t(`app.s.${a.status}`)}</span></div>
                          <Stages status={a.status} />
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {d.reminders.length > 0 && (
                  <section className="panel">
                    <header><h2>{t("dash.reminders")}</h2></header>
                    <ul className="list">
                      {d.reminders.map((r, i) => (
                        <li key={i} className="row nowrap" style={{ alignItems: "flex-start" }}>
                          <AlarmClock size={17} aria-hidden style={{ marginTop: 4, color: r.urgency === "overdue" ? "var(--no)" : "var(--ink-3)" }} />
                          <div className="grow">{r.kind === "document_expiry" ? `${t(`k.${r.doc_type ?? "other"}`)}: ${t("docs.expiry_word")}` : r.title}<div className="tiny">{date(r.due_on)}</div></div>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {d.activity.length > 0 && (
                  <section className="panel">
                    <header><h2>{t("dash.activity")}</h2></header>
                    <ul className="list small">
                      {d.activity.slice(0, 7).map((a, i) => (
                        <li key={i} className="row-between nowrap" style={{ alignItems: "flex-start" }}>
                          <span>
                            {a.kind === "status" ? t(`app.s.${a.status}`) : a.note}
                            {a.scheme_id && <span className="tiny" lang="en"> {nameOf(a.scheme_id)}</span>}
                          </span>
                          <span className="tiny" style={{ whiteSpace: "nowrap" }}>{date(a.at)}</span>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </div>
            </>
          );
        }}
      </Async>
    </div>
  );
}
