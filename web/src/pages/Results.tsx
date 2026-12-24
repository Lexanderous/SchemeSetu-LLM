import { ListChecks } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ResultCard, shortName } from "../components/scheme";
import { Async, Empty, Skeleton, Tabs, Verdict } from "../components/ui";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Recommendations, Result } from "../lib/types";

type View = "eligible" | "needs_info" | "not_eligible" | "alternatives" | "recent";

/** Loads the signed-in person's results; pages use it to share one empty state. */
export function useResults() {
  const { user } = useApp();
  return { user, load: useLoad<Recommendations>(user ? "/recommendations" : null) };
}

export function NoAnswersYet() {
  const { t } = useI18n();
  return (
    <Empty icon={ListChecks} title={t("dash.empty_title")} body={t("dash.empty_body")}>
      <Link className="btn" to="/start">{t("land.cta")}</Link>
    </Empty>
  );
}

export function Results() {
  const { t } = useI18n();
  const { user, load } = useResults();
  const [params, setParams] = useSearchParams();
  const [category, setCategory] = useState("");
  const view = (params.get("view") as View) ?? "eligible";
  const setView = (v: View) => setParams({ view: v }, { replace: true });
  const none = load.data && load.data.counts.eligible === 0 && load.data.counts.needs_info > 0 && !params.get("view");
  useEffect(() => {
    if (none) setParams({ view: "needs_info" }, { replace: true });
  }, [none, setParams]);

  if (!user || (load.data && load.data.facts_used.length === 0)) return <div className="page"><NoAnswersYet /></div>;
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>{t("nav.results")}</h1><p>{t("common.original")}</p></div>
        <Link className="btn quiet" to="/start">{t("dash.continue")}</Link>
      </div>
      <Async load={load}>
        {(d) => {
          const pairs = new Map<string, { r: Result; from: Result[] }>();
          for (const r of d.results)
            for (const a of r.alternatives) {
              const target = d.results.find((x) => x.scheme_id === a.scheme_id)!;
              const entry = pairs.get(a.scheme_id) ?? { r: target, from: [] };
              entry.from.push(r);
              pairs.set(a.scheme_id, entry);
            }
          const lists: Record<View, Result[]> = {
            eligible: d.results.filter((r) => r.group === "eligible"),
            needs_info: d.results.filter((r) => r.group === "needs_info"),
            not_eligible: d.results.filter((r) => r.group === "not_eligible"),
            alternatives: [...pairs.values()].map((p) => p.r),
            recent: d.results.filter((r) => r.is_new),
          };
          const shown = lists[view].filter((r) => !category || r.categories.includes(category));
          const categories = [...new Set(lists[view].flatMap((r) => r.categories))].sort();
          return (
            <>
              <Tabs label={t("nav.results")} value={view} onChange={(v) => { setCategory(""); setView(v); }} tabs={(Object.keys(lists) as View[]).map((id) => ({ id, label: t(`group.${id}`), count: lists[id].length }))} />
              {categories.length > 1 && (
                <div className="choices">
                  {["", ...categories].map((c) => (
                    <button key={c} className="choice" style={{ minHeight: 34, fontSize: 14.5 }} aria-pressed={category === c} onClick={() => setCategory(c)}>
                      {c ? t(`c.${c}`) : t("disc.any")}
                    </button>
                  ))}
                </div>
              )}
              {shown.length === 0 ? (
                <Empty icon={ListChecks} title={t("disc.none_title")}><Link className="btn quiet" to="/schemes">{t("land.browse")}</Link></Empty>
              ) : (
                <div className="cards">
                  {shown.map((r) => (
                    <div key={r.scheme_id} className="stack-s">
                      <ResultCard r={r} />
                      {view === "alternatives" && (
                        <p className="tiny">{t("l.instead", { names: pairs.get(r.scheme_id)!.from.slice(0, 3).map((x) => shortName(x.name)).join(", ") })}</p>
                      )}
                      {view === "not_eligible" && r.alternatives.length > 0 && (
                        <div className="small stack-s">
                          <span className="muted">{t("group.alternatives")}</span>
                          {r.alternatives.map((a) => (
                            <Link key={a.scheme_id} to={`/schemes/${a.scheme_id}`} className="row-between"><span lang="en">{shortName(a.name)}</span><Verdict group={a.group} /></Link>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </>
          );
        }}
      </Async>
      {load.loading && !load.data && <Skeleton lines={5} />}
    </div>
  );
}
