import { FileUp } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { FactInput, NUMERIC, Skeleton } from "../components/ui";
import { get, put } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp } from "../lib/store";
import type { Fact, Group, Profile, Recommendations } from "../lib/types";

export function Start() {
  const { t, value } = useI18n();
  const { ensureUser, attempt, meta } = useApp();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [counts, setCounts] = useState<Record<Group, number> | null>(null);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const states = meta?.states.map((s) => s.id) ?? [];

  const refresh = (p: Profile) => {
    setProfile(p);
    setDraft("");
    get<Recommendations>("/recommendations").then((r) => setCounts(r.counts)).catch(() => undefined);
  };
  useEffect(() => {
    void attempt(async () => {
      await ensureUser();
      refresh(await get<Profile>("/profile"));
    });
    // runs once: later updates come from answering
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const answer = async (field: string, v: Fact) => {
    setBusy(true);
    const p = await attempt(() => put<Profile>(`/profile?skip=${skipped.join(",")}`, { facts: { [field]: v }, source: "interview" }));
    setBusy(false);
    if (p) refresh(p);
  };
  const skip = async (field: string) => {
    const next = [...skipped, field];
    setSkipped(next);
    const p = await attempt(() => get<Profile>(`/profile?skip=${next.join(",")}`));
    if (p) refresh(p);
  };

  const q = profile?.next_question;
  const numeric = q && q.field in NUMERIC;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t("start.title")}</h1>
          <p>{t("start.intro")}</p>
        </div>
        <Link className="btn quiet" to="/documents"><FileUp size={17} aria-hidden /> {t("start.upload")}</Link>
      </div>
      <div className="split">
        <div className="panel stack ask">
          {!profile ? (
            <Skeleton lines={4} height={30} />
          ) : q ? (
            <>
              <p className="tiny" aria-live="polite">{t("start.open", { n: q.undecided_schemes })}</p>
              <label className="q" htmlFor="answer" key={q.field}>{t(`q.${q.field}`)}</label>
              <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0 }}>
                {numeric || q.field === "state" ? (
                  <form
                    className="row nowrap"
                    style={{ maxWidth: 420 }}
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (draft !== "") void answer(q.field, numeric ? Number(draft) : draft);
                    }}
                  >
                    {numeric ? (
                      <input id="answer" className="input num" type="number" inputMode="decimal" min={0} max={NUMERIC[q.field].max} step={NUMERIC[q.field].step} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus required />
                    ) : (
                      <FactInput id="answer" field="state" value={draft || undefined} onChange={(v) => setDraft(String(v))} states={states} />
                    )}
                    <button className="btn" disabled={draft === ""}>{t("common.next")}</button>
                  </form>
                ) : (
                  <FactInput field={q.field} value={undefined} onChange={(v) => void answer(q.field, v)} states={states} />
                )}
              </fieldset>
              <button className="btn ghost sm" style={{ justifySelf: "start", marginLeft: -8 }} onClick={() => void skip(q.field)}>{t("start.skip")}</button>
            </>
          ) : (
            <>
              <h2>{t("start.done")}</h2>
              <Link className="btn lg" style={{ justifySelf: "start" }} to="/results">{t("start.see")}</Link>
            </>
          )}
        </div>
        <div className="stack">
          <div className="panel stack-s">
            {counts ? (
              <div className="tally" aria-live="polite">
                {(["eligible", "needs_info", "not_eligible"] as Group[]).map((g) => (
                  <div key={g}><b>{counts[g]}</b><span className="small muted">{t(`group.${g}`)}</span></div>
                ))}
              </div>
            ) : <Skeleton lines={2} />}
            {counts && counts.eligible > 0 && q && <Link className="btn quiet sm" style={{ justifySelf: "start" }} to="/results">{t("start.see")}</Link>}
          </div>
          {profile && Object.keys(profile.facts).length > 0 && (
            <div className="panel">
              <header><h2>{t("start.answers")}</h2><Link to="/profile" className="small">{t("nav.profile")}</Link></header>
              <dl className="stack-s small">
                {Object.entries(profile.facts).reverse().map(([f, v]) => (
                  <div key={f} className="row-between nowrap"><dt className="muted">{t(`f.${f}`)}</dt><dd>{value(f, v)}</dd></div>
                ))}
              </dl>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

