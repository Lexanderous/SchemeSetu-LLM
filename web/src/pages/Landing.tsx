import { ArrowRight } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Brand, Preferences } from "../App";
import { CatalogCard, shortName } from "../components/scheme";
import { Bridge, Skeleton, Verdict } from "../components/ui";
import { post } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Fact, Facts, Recommendations, SchemeCard } from "../lib/types";

const START: Facts = { state: "west_bengal", gender: "female", age: 45, is_bpl: true, is_income_taxpayer: false, is_govt_employee: false };

/** Real results from the rule engine for a handful of answers the visitor can change. Nothing is stored. */
function TryIt() {
  const { t, value, condition } = useI18n();
  const [facts, setFacts] = useState<Facts>(START);
  const [out, setOut] = useState<Recommendations | null>(null);
  const [pick, setPick] = useState("ignwps");
  const latest = useRef(0);
  useEffect(() => {
    const id = ++latest.current;
    const timer = setTimeout(() => {
      post<Recommendations>("/recommendations", { facts }).then((r) => id === latest.current && setOut(r)).catch(() => undefined);
    }, 120);
    return () => clearTimeout(timer);
  }, [facts]);
  const set = (k: string, v: Fact) => setFacts((f) => ({ ...f, [k]: v }));
  const r = out?.results.find((x) => x.scheme_id === pick);
  const choice = (field: string, options: Fact[]) => (
    <div className="row-between" key={field}>
      <span className="small" style={{ fontWeight: 540 }}>{t(`f.${field}`)}</span>
      <div className="choices">
        {options.map((o) => (
          <button key={String(o)} className="choice" style={{ minHeight: 36, padding: "0 12px", fontSize: 15 }} aria-pressed={facts[field] === o} onClick={() => set(field, o)}>
            {value(field, o)}
          </button>
        ))}
      </div>
    </div>
  );
  return (
    <div className="try stack">
      <p className="small muted">{t("land.try")}</p>
      {choice("marital_status", ["married", "widowed"])}
      {choice("is_bpl", [true, false])}
      <div className="row-between nowrap">
        <label htmlFor="try-age" className="small" style={{ fontWeight: 540 }}>{t("f.age")}</label>
        <input id="try-age" type="range" min={18} max={85} value={Number(facts.age)} onChange={(e) => set("age", Number(e.target.value))} style={{ flex: 1, maxWidth: 230, accentColor: "var(--brand)" }} />
        <b className="num" style={{ width: 62, textAlign: "right" }}>{value("age", facts.age)}</b>
      </div>
      <hr style={{ border: 0, borderTop: "1px solid var(--line)", margin: 0, width: "100%" }} />
      {!r ? (
        <Skeleton lines={4} />
      ) : (
        <div className="stack-s" aria-live="polite">
          <div className="row-between">
            <h3 lang="en">{shortName(r.name)}</h3>
            <Verdict group={r.group} />
          </div>
          <Bridge big spans={r.conditions} />
          <ul className="small stack-s" style={{ gap: 3 }}>
            {r.conditions.map((c, i) => (
              <li key={i} className="row-between nowrap">
                <span>{condition(c)}</span>
                <span className="tiny">{t(`state.${c.outcome}`)}</span>
              </li>
            ))}
          </ul>
          <div className="choices" style={{ marginTop: 6 }}>
            {["ignwps", "annapurna_wb", "ignoaps"].map((id) => {
              const s = out!.results.find((x) => x.scheme_id === id);
              return s ? (
                <button key={id} className="btn ghost sm" aria-pressed={id === pick} style={{ textDecoration: id === pick ? "underline" : "none" }} onClick={() => setPick(id)} lang="en">
                  {shortName(s.name)}
                </button>
              ) : null;
            })}
          </div>
        </div>
      )}
    </div>
  );
}

export function Landing() {
  const { t } = useI18n();
  const { meta, user } = useApp();
  const schemes = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  const names = Object.fromEntries((schemes.data?.schemes ?? []).map((s) => [s.scheme_id, s.name]));
  const featured = ["annapurna_wb", "vbgramg", "pm_jay", "kanyashree", "pm_kisan", "igndps"]
    .map((id) => schemes.data?.schemes.find((s) => s.scheme_id === id))
    .filter((s): s is SchemeCard => Boolean(s));
  return (
    <div className="landing">
      <header className="topbar">
        <Brand />
        <Preferences />
        <Link className="btn quiet sm" to={user ? "/dashboard" : "/account"}>{t(user ? "nav.dashboard" : "acc.signin")}</Link>
      </header>
      <main id="main" tabIndex={-1} style={{ outline: 0 }}>
        <section className="hero">
          <div className="wrap">
            <div>
              <h1>{t("land.title")}</h1>
              <p className="lead">{t("land.lead", { n: meta?.stats.active ?? 23 })}</p>
              <div className="row">
                <Link className="btn lg" to="/start">{t("land.cta")} <ArrowRight size={19} aria-hidden /></Link>
                <Link className="btn quiet lg" to="/schemes">{t("land.browse")}</Link>
              </div>
            </div>
            <TryIt />
          </div>
        </section>
        <section className="band">
          <div className="wrap">
            <h2>{t("l.bridge_h")}</h2>
            <p className="sub">{t("l.bridge_b")}</p>
            <ol className="how">
              <li><h3>{t("l.s1h")}</h3><p className="muted">{t("l.s1b")}</p></li>
              <li><h3>{t("l.s2h")}</h3><p className="muted">{t("l.s2b")}</p></li>
              <li><h3>{t("l.s3h")}</h3><p className="muted">{t("l.s3b")}</p></li>
            </ol>
          </div>
        </section>
        <section className="band alt">
          <div className="wrap">
            <div className="row-between">
              <h2>{t("l.cat_h")}</h2>
              <Link to="/schemes">{t("l.see_all", { n: meta?.stats.active ?? "" })}</Link>
            </div>
            <p className="sub">{t("l.cat_b")}</p>
            <div className="cards" style={{ marginTop: 28 }}>
              {featured.length ? featured.map((s) => <CatalogCard key={s.scheme_id} s={s} names={names} />) : <Skeleton lines={5} height={30} />}
            </div>
          </div>
        </section>
        <section className="band">
          <div className="wrap halves" style={{ gap: 48 }}>
            <div>
              <h2>{t("l.ask_h")}</h2>
              <p className="sub">{t("l.ask_b")}</p>
            </div>
            <ul className="stack-s">
              {[t("l.q1"), "लक्ष्मीर भंडार की जगह अब क्या है?", "মেয়ের বিয়ের জন্য কী সাহায্য আছে?", t("l.q2")].map((q) => (
                <li key={q}>
                  <Link className="btn quiet" style={{ justifyContent: "space-between", width: "100%", minHeight: 50, height: "auto", padding: "10px 16px" }} to={`/assistant?q=${encodeURIComponent(q)}`}>
                    <span>{q}</span> <ArrowRight size={17} aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </section>
        <section className="band alt">
          <div className="wrap">
            <h2>{t("l.who_h")}</h2>
            <p className="sub">{t("l.who_b")}</p>
            <div className="compare">
              <div><h3>{t("l.w1h")}</h3><p className="muted small">{t("l.w1b")}</p></div>
              <div><h3>{t("l.w2h")}</h3><p className="muted small">{t("l.w2b")}</p></div>
              <div><h3>{t("l.w3h")}</h3><p className="muted small">{t("l.w3b")}</p></div>
              <div><h3>{t("l.w4h")}</h3><p className="muted small">{t("l.w4b")}</p></div>
            </div>
          </div>
        </section>
      </main>
      <footer>
        <div className="wrap row-between" style={{ alignItems: "flex-start", gap: 32 }}>
          <div className="stack-s" style={{ maxWidth: 460 }}>
            <strong style={{ color: "#fff", fontSize: 18 }}>SchemeSetu</strong>
            <p>{t("l.foot")}</p>
          </div>
          <nav className="stack-s" aria-label="Footer">
            <Link to="/schemes">{t("disc.title")}</Link>
            <Link to="/start">{t("start.title")}</Link>
            <Link to="/assistant">{t("nav.assistant")}</Link>
          </nav>
          <nav className="stack-s" aria-label="Project">
            <Link to="/explain">{t("nav.explain")}</Link>
            <Link to="/account">{t("l.privacy")}</Link>
            <a href="https://github.com/Lexanderous/SchemeSetu-LLM">{t("l.source")}</a>
          </nav>
        </div>
      </footer>
    </div>
  );
}
