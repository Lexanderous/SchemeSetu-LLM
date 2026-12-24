import { FlaskConical } from "lucide-react";
import type { ReactNode } from "react";
import { Bars } from "../components/charts";
import { Async, Empty } from "../components/ui";
import { useLoad } from "../lib/store";

/** Every benchmark file has the same outline, so a new one appears here without new code. */
interface Report {
  title: string;
  generated_on: string;
  dataset: string;
  environment?: string;
  tables: { title: string; note?: string; columns: string[]; rows: (string | number | null)[][]; chart?: { label: number; value: number; max?: number } }[];
  limitations?: string[];
}

const show = (v: string | number | null): ReactNode => (v === null ? "-" : typeof v === "number" ? (Number.isInteger(v) ? v.toLocaleString("en-IN") : v.toFixed(3)) : v);

export function Benchmarks() {
  const load = useLoad<Record<string, Report>>("/admin/benchmarks");
  return (
    <Async load={load} lines={8}>
      {(all) => {
        const reports = Object.entries(all).filter(([, r]) => Array.isArray(r.tables));
        if (!reports.length) return <Empty icon={FlaskConical} title="No benchmark results yet" body="Run `schemesetu benchmark` to produce them. This page only shows measured results." />;
        return (
          <div className="stack-l">
            <p className="muted">Written by the benchmark commands in the repository. Nothing on this page is typed in by hand.</p>
            {reports.map(([id, r]) => (
              <section key={id} className="stack">
                <div><h2>{r.title}</h2><p className="small muted">{r.dataset}</p><p className="tiny">Run on {r.generated_on}{r.environment ? `, ${r.environment}` : ""}</p></div>
                {r.tables.map((t) => (
                  <div key={t.title} className="panel stack">
                    <h3>{t.title}</h3>
                    {t.chart && <Bars max={t.chart.max} rows={t.rows.filter((x) => typeof x[t.chart!.value] === "number").map((x, i) => ({ key: String(i), label: x[t.chart!.label], value: x[t.chart!.value] as number }))} />}
                    <div className="table-wrap"><table><thead><tr>{t.columns.map((c, i) => <th key={c} className={typeof t.rows[0]?.[i] === "number" ? "num" : ""}>{c}</th>)}</tr></thead><tbody>{t.rows.map((x, i) => <tr key={i}>{x.map((v, j) => <td key={j} className={typeof v === "number" ? "num" : ""}>{show(v)}</td>)}</tr>)}</tbody></table></div>
                    {t.note && <p className="small muted">{t.note}</p>}
                  </div>
                ))}
                {r.limitations && <ul className="small muted stack-s">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>}
              </section>
            ))}
          </div>
        );
      }}
    </Async>
  );
}
