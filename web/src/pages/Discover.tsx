import { Search, SearchX, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { CatalogCard } from "../components/scheme";
import { Async, Empty, Note } from "../components/ui";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { SchemeCard } from "../lib/types";
import { useResults } from "./Results";

const FILTERS = ["state", "category", "level", "age", "income", "closed"] as const;

export function Discover() {
  const { t } = useI18n();
  const { meta } = useApp();
  const { load: results } = useResults();
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState(params.get("q") ?? "");
  const q = params.get("q") ?? "";
  const load = useLoad<{ schemes: SchemeCard[]; total: number }>(q ? `/catalog?q=${encodeURIComponent(q)}` : "/catalog");
  const all = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  const f = Object.fromEntries(FILTERS.map((k) => [k, params.get(k) ?? ""])) as Record<(typeof FILTERS)[number], string>;
  const sort = params.get("sort") ?? (q ? "match" : "match");
  const set = (k: string, v: string) =>
    setParams((p) => { v ? p.set(k, v) : p.delete(k); return p; }, { replace: true });

  useEffect(() => {
    const timer = setTimeout(() => { if (text.trim() !== q) set("q", text.trim()); }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);

  const groups = useMemo(() => new Map(results.data?.facts_used.length ? results.data.results.map((r) => [r.scheme_id, r.group]) : []), [results.data]);
  const names = Object.fromEntries((all.data?.schemes ?? []).map((s) => [s.scheme_id, s.name]));
  const noCatalogue = f.state && meta?.states.find((s) => s.id === f.state)?.schemes === 0;
  const active = FILTERS.some((k) => f[k]) || q;

  const visible = (list: SchemeCard[]) => {
    const age = f.age === "" ? null : Number(f.age);
    const income = f.income === "" ? null : Number(f.income);
    const order = { eligible: 0, needs_info: 1, not_eligible: 2 };
    const out = list.filter(
      (s) =>
        // a search by name should still find a scheme that has been replaced
        (f.closed || q || s.status === "active") &&
        (!f.state || s.level === "central" || s.state === f.state) &&
        (!f.level || s.level === f.level) &&
        (!f.category || s.categories.includes(f.category)) &&
        (age === null || ((s.limits.min_age ?? 0) <= age && (s.limits.max_age ?? 200) >= age)) &&
        (income === null || (s.limits.max_income ?? Infinity) >= income),
    );
    if (sort === "name") return out.sort((a, b) => a.name.localeCompare(b.name));
    if (sort === "verified") return out.sort((a, b) => b.last_verified_on.localeCompare(a.last_verified_on) || Number(a.needs_human_check) - Number(b.needs_human_check));
    if (!q && groups.size) return out.sort((a, b) => order[groups.get(a.scheme_id) ?? "not_eligible"] - order[groups.get(b.scheme_id) ?? "not_eligible"]);
    return out;
  };

  return (
    <div className="page">
      <div className="page-head"><div><h1>{t("disc.title")}</h1><p>{t("common.original")}</p></div></div>
      <div className="panel stack">
        <div className="row nowrap" style={{ position: "relative" }}>
          <Search size={19} aria-hidden style={{ position: "absolute", left: 13, color: "var(--ink-3)" }} />
          <input className="input" style={{ paddingLeft: 42, minHeight: 48, fontSize: 17 }} type="search" aria-label={t("disc.search")} placeholder={t("disc.search")} value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        <div className="row" style={{ alignItems: "flex-end", gap: 12 }}>
          <div className="field" style={{ flex: "1 1 180px" }}>
            <label htmlFor="f-state">{t("disc.state")}</label>
            <select id="f-state" className="input" value={f.state} onChange={(e) => set("state", e.target.value)}>
              <option value="">{t("disc.any")}</option>
              {meta?.states.slice().sort((a, b) => b.schemes - a.schemes || a.id.localeCompare(b.id)).map((s) => <option key={s.id} value={s.id}>{t(`s.${s.id}`)}{s.schemes ? ` (${s.schemes})` : ""}</option>)}
            </select>
          </div>
          <div className="field" style={{ flex: "1 1 160px" }}>
            <label htmlFor="f-cat">{t("disc.category")}</label>
            <select id="f-cat" className="input" value={f.category} onChange={(e) => set("category", e.target.value)}>
              <option value="">{t("disc.any")}</option>
              {meta?.categories.map((c) => <option key={c} value={c}>{t(`c.${c}`)}</option>)}
            </select>
          </div>
          <div className="field" style={{ flex: "1 1 130px" }}>
            <label htmlFor="f-level">{t("disc.level")}</label>
            <select id="f-level" className="input" value={f.level} onChange={(e) => set("level", e.target.value)}>
              <option value="">{t("disc.any")}</option>
              <option value="central">{t("card.central")}</option>
              <option value="state">{t("disc.state")}</option>
            </select>
          </div>
          <div className="field" style={{ flex: "0 1 110px" }}>
            <label htmlFor="f-age">{t("disc.my_age")}</label>
            <input id="f-age" className="input num" type="number" min={0} max={120} value={f.age} onChange={(e) => set("age", e.target.value)} />
          </div>
          <div className="field" style={{ flex: "1 1 190px" }}>
            <label htmlFor="f-income">{t("disc.my_income")}</label>
            <input id="f-income" className="input num" type="number" min={0} step={1000} value={f.income} onChange={(e) => set("income", e.target.value)} />
          </div>
          <div className="field" style={{ flex: "1 1 130px" }}>
            <label htmlFor="f-sort">{t("disc.sort")}</label>
            <select id="f-sort" className="input" value={sort} onChange={(e) => set("sort", e.target.value)}>
              <option value="match">{t("disc.sort_match")}</option>
              <option value="name">{t("disc.sort_name")}</option>
              <option value="verified">{t("disc.sort_verified")}</option>
            </select>
          </div>
        </div>
        <div className="row-between">
          <label className="check"><input type="checkbox" checked={Boolean(f.closed)} onChange={(e) => set("closed", e.target.checked ? "1" : "")} />{t("disc.show_closed")}</label>
          {active && <button className="btn ghost sm" onClick={() => { setText(""); setParams({}, { replace: true }); }}><X size={15} aria-hidden /> {t("disc.clear")}</button>}
        </div>
      </div>
      {noCatalogue && <Note>{t("disc.no_state", { state: t(`s.${f.state}`) })}</Note>}
      <Async load={load} lines={8}>
        {(d) => {
          const list = visible([...d.schemes]);
          return list.length ? (
            <>
              <p className="small muted" aria-live="polite">{t("disc.found", { n: list.length })}</p>
              <div className="cards">{list.map((s) => <CatalogCard key={s.scheme_id} s={s} group={groups.get(s.scheme_id)} names={names} />)}</div>
            </>
          ) : (
            <Empty icon={SearchX} title={t("disc.none_title")} body={t("disc.none_body")}>
              {q && <Link className="btn quiet" to={`/assistant?q=${encodeURIComponent(q)}`}>{t("nav.assistant")}</Link>}
            </Empty>
          );
        }}
      </Async>
    </div>
  );
}
