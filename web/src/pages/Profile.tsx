import { FileCheck2, X } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router";
import { Async, FactInput } from "../components/ui";
import { put } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Fact, Profile } from "../lib/types";

const GROUPS: [string, string[]][] = [
  ["about", ["age", "gender", "state", "residence", "social_category", "disability_percent"]],
  ["household", ["annual_income", "is_bpl", "has_pucca_house", "has_lpg_connection", "has_bank_account", "is_income_taxpayer"]],
  ["work", ["occupation", "is_govt_employee", "is_epfo_member", "land_holding_hectares", "is_recorded_sharecropper", "education_level", "school_class", "attends_govt_school", "is_starting_new_enterprise"]],
  ["family", ["marital_status", "num_children", "has_girl_child_under_10", "is_pregnant", "is_getting_married"]],
];

export function ProfilePage() {
  const { t } = useI18n();
  const { user, ensureUser, attempt, meta } = useApp();
  const load = useLoad<Profile>(user ? "/profile" : null);
  useEffect(() => { if (!user) void attempt(ensureUser); }, [user, attempt, ensureUser]);
  const save = async (field: string, v: Fact | null) => {
    const p = await attempt(() => put<Profile>("/profile", { facts: { [field]: v }, source: "user" }), t("prof.saved"));
    if (p) load.setData(p);
  };
  return (
    <div className="page">
      <div className="page-head"><div><h1>{t("prof.title")}</h1><p>{t("prof.intro")}</p></div><Link className="btn quiet" to="/start">{t("dash.continue")}</Link></div>
      <Async load={load} lines={10}>
        {(p) => (
          <div className="stack">
            {GROUPS.map(([g, fields]) => (
              <section key={g} className="panel stack">
                <h2>{t(`prof.g.${g}`)}</h2>
                <div className="halves" style={{ gap: "22px 32px" }}>
                  {fields.map((f) => {
                    const from = p.provenance[f];
                    return (
                      <div key={f} className="field">
                        <div className="row-between nowrap">
                          <label htmlFor={`p-${f}`} className="label">{t(`f.${f}`)}</label>
                          {p.facts[f] !== undefined && <button className="btn ghost sm" style={{ minHeight: 24 }} aria-label={`${t("common.delete")}: ${t(`f.${f}`)}`} onClick={() => void save(f, null)}><X size={14} aria-hidden /></button>}
                        </div>
                        <FactInput id={`p-${f}`} field={f} value={p.facts[f]} states={meta?.states.map((s) => s.id) ?? []} onChange={(v) => void save(f, v)} />
                        {from?.source === "document" && <span className="hint row" style={{ gap: 5 }}><FileCheck2 size={14} aria-hidden /> {t("prof.from_document")}</span>}
                      </div>
                    );
                  })}
                </div>
              </section>
            ))}
          </div>
        )}
      </Async>
    </div>
  );
}
