import { FileText, FileUp, Trash2, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Async, Confirm, Dialog, Empty, Mark, Note, Skeleton } from "../components/ui";
import { api, del, post, request } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { UserDocument } from "../lib/types";

const COMMON = ["name", "issuing_authority", "certificate_number", "issued_on", "valid_until", "district", "state"];
const BY_TYPE: Record<string, string[]> = {
  income_certificate: ["annual_income", "address"],
  caste_certificate: ["category", "address"],
  disability_certificate: ["disability_percent", "date_of_birth", "gender"],
  birth_certificate: ["date_of_birth", "gender"],
  address_proof: ["address", "date_of_birth"],
  age_proof: ["date_of_birth"],
  land_record: ["land_area"],
  bank_passbook: ["address"],
  ration_card: ["category", "address"],
  enrolment_certificate: ["class", "date_of_birth"],
};
const DATES = ["date_of_birth", "issued_on", "valid_until"];
const NUMBERS = ["annual_income", "disability_percent", "land_area", "class"];
const CHOICES: Record<string, string[]> = { category: ["sc", "st", "obc", "general", "bpl"], gender: ["female", "male", "transgender"] };
/** Which profile fact a document field can fill, mirroring facts_from() on the server. */
const PROFILE: Record<string, string> = { annual_income: "annual_income", date_of_birth: "age", state: "state", category: "social_category", disability_percent: "disability_percent", gender: "gender", land_area: "land_holding_hectares", class: "school_class" };

export function Review({ doc, onClose, onDone }: { doc: UserDocument; onClose: () => void; onDone: () => void }) {
  const { t, date } = useI18n();
  const { attempt, meta, toast } = useApp();
  const found = Object.fromEntries((doc.extraction?.fields ?? []).map((f) => [f.field, f]));
  const [kind, setKind] = useState(doc.doc_type ?? "");
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(doc.extraction?.confirmed ?? Object.fromEntries(Object.values(found).map((f) => [f.field, f.value]))).map(([k, v]) => [k, String(v)])),
  );
  const [use, setUse] = useState<Record<string, boolean>>({});
  const [preview, setPreview] = useState<string | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const fields = [...new Set([...(BY_TYPE[kind] ?? []), ...COMMON])];

  useEffect(() => {
    let url: string | null = null;
    request("GET", `/documents/${doc.id}/preview`)
      .then(async (r) => { if (!r.ok) throw new Error(); url = URL.createObjectURL(await r.blob()); setPreview(url); })
      .catch(() => setPreview(null));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [doc.id]);

  const save = async () => {
    setBusy(true);
    const facts = fields.filter((f) => PROFILE[f] && values[f] && (use[f] ?? true)).map((f) => PROFILE[f]);
    if (kind === "bank_passbook") facts.push("has_bank_account");
    if (values.category === "bpl") facts.push("is_bpl");
    const clean = Object.fromEntries(fields.filter((f) => values[f]).map((f) => [f, values[f]]));
    const out = await attempt(() => post<{ profile_updated: string[]; checklists_updated: number }>(`/documents/${doc.id}/confirm`, { doc_type: kind, fields: clean, update_profile: facts }));
    setBusy(false);
    if (out) { toast(t("prof.saved")); onDone(); onClose(); }
  };

  return (
    <Dialog title={t("docs.review")} onClose={onClose} wide>
      <div className="review">
        <figure>
          {preview === undefined ? <Skeleton lines={8} height={30} /> : preview ? <img src={preview} alt={doc.file_name} /> : <Empty icon={FileText} title={doc.file_name} />}
        </figure>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <div className="field">
            <label htmlFor="kind">{t("docs.type")}</label>
            <select id="kind" className="input" required value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="" disabled>-</option>
              {Object.keys(meta?.document_kinds ?? {}).filter((k) => k !== "aadhaar").map((k) => <option key={k} value={k}>{t(`k.${k}`)}</option>)}
            </select>
            {doc.extraction && <span className="hint">{t("docs.quality", { pct: `${Math.round(doc.extraction.quality * 100)}%` })}{doc.engine && <span className="mono"> {doc.engine}</span>}</span>}
          </div>
          {fields.map((f) => {
            const hit = found[f];
            const low = hit && hit.confidence < 0.75 && String(hit.value) === values[f];
            const set = (v: string) => setValues((all) => ({ ...all, [f]: v }));
            const late = f === "valid_until" && values[f] && values[f] < new Date().toISOString().slice(0, 10);
            return (
              <div className="field" key={f}>
                <label htmlFor={`v-${f}`} className="row-between"><span>{t(`d.${f}`)}</span>
                  {hit && <span className="tiny num" title={hit.raw}>{Math.round(hit.confidence * 100)}%</span>}
                </label>
                {f === "state" ? (
                  <select id={`v-${f}`} className="input" value={values[f] ?? ""} onChange={(e) => set(e.target.value)}><option value="" />{meta?.states.map((s) => <option key={s.id} value={s.id}>{t(`s.${s.id}`)}</option>)}</select>
                ) : CHOICES[f] ? (
                  <select id={`v-${f}`} className="input" value={values[f] ?? ""} onChange={(e) => set(e.target.value)}><option value="" />{CHOICES[f].map((c) => <option key={c} value={c}>{t(`v.${c}`)}</option>)}</select>
                ) : (
                  <input id={`v-${f}`} className="input" type={DATES.includes(f) ? "date" : NUMBERS.includes(f) ? "number" : "text"} step="any" min={NUMBERS.includes(f) ? 0 : undefined} value={values[f] ?? ""} onChange={(e) => set(e.target.value)} />
                )}
                {low && <span className="error">{t("docs.low")}</span>}
                {late && <span className="error">{t("docs.expired")} ({date(values[f])})</span>}
                {!hit && !values[f] && doc.extraction?.missing.includes(f) && <span className="hint">{t("docs.not_found")}</span>}
                {PROFILE[f] && values[f] && !(f === "category" && values[f] === "general") && (
                  <label className="check small"><input type="checkbox" checked={use[f] ?? true} onChange={(e) => setUse((u) => ({ ...u, [f]: e.target.checked }))} />{t("docs.to_profile")}: {t(`f.${f === "category" && values[f] === "bpl" ? "is_bpl" : PROFILE[f]}`)}</label>
                )}
              </div>
            );
          })}
          <button className="btn" disabled={busy || !kind}>{t("docs.confirm")}</button>
        </form>
      </div>
    </Dialog>
  );
}

interface Uploading { key: number; name: string; error?: string }

export function Documents() {
  const { t, date } = useI18n();
  const { user, ensureUser, attempt, meta } = useApp();
  const load = useLoad<UserDocument[]>(user ? "/documents" : null);
  const [over, setOver] = useState(false);
  const [queue, setQueue] = useState<Uploading[]>([]);
  const [open, setOpen] = useState<UserDocument | null>(null);
  const [removing, setRemoving] = useState<UserDocument | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const seq = useRef(0);
  const pending = load.data?.some((d) => d.status === "queued" || d.status === "processing");
  const { reload } = load;

  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => void reload(), 1500);
    return () => clearInterval(timer);
  }, [pending, reload]);

  const upload = useCallback(async (files: File[]) => {
    if (!files.length) return;
    if (!(await attempt(ensureUser))) return;
    const items = files.map((file) => ({ key: seq.current++, file }));
    setQueue((q) => [...q, ...items.map((i) => ({ key: i.key, name: i.file.name }))]);
    for (const { key, file } of items) {
      const form = new FormData();
      form.append("file", file, file.name);
      try {
        await api("POST", "/documents", form);
        setQueue((q) => q.filter((x) => x.key !== key));
      } catch (e) {
        setQueue((q) => q.map((x) => (x.key === key ? { ...x, error: (e as Error).message } : x)));
      }
      await reload();
    }
  }, [attempt, ensureUser, reload]);

  return (
    <div className="page">
      <div className="page-head"><div><h1>{t("docs.title")}</h1><p>{t("docs.intro")}</p></div></div>
      <div className={`drop ${over ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); void upload([...e.dataTransfer.files]); }}>
        <UploadCloud size={30} color="var(--brand)" aria-hidden />
        <h2>{t("docs.drop")}</h2>
        <button className="btn" onClick={() => input.current?.click()}><FileUp size={17} aria-hidden /> {t("docs.choose")}</button>
        <input ref={input} type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" aria-label={t("docs.choose")} onChange={(e) => { void upload([...(e.target.files ?? [])]); e.target.value = ""; }} />
        <p className="small muted">{t("docs.limits", { mb: 10 })}</p>
        <p className="tiny">{t("docs.privacy", { days: 180 })}</p>
      </div>
      {meta && !meta.engine.ocr && <Note><span lang="en">Photos and scans cannot be read in this environment because text recognition is not installed. PDFs with real text work, and you can always type the details yourself.</span></Note>}
      {queue.length > 0 && (
        <ul className="stack-s">
          {queue.map((q) => (
            <li key={q.key} className={`note ${q.error ? "bad" : ""}`} role={q.error ? "alert" : "status"}>
              <span className="grow">{q.name}{q.error ? `: ${q.error}` : ""}</span>
              {q.error ? <button className="btn ghost sm" onClick={() => setQueue((all) => all.filter((x) => x.key !== q.key))}>{t("common.close")}</button> : <span className="typing"><i /><i /><i /></span>}
            </li>
          ))}
        </ul>
      )}
      {user && (
        <Async load={load}>
          {(docs) => docs.length === 0 ? <Empty icon={FileText} title={t("docs.empty")} /> : (
            <ul className="panel list">
              {docs.map((d) => (
                <li key={d.id} className="row-between">
                  <div className="row nowrap grow" style={{ alignItems: "flex-start", flexBasis: 230 }}>
                    {d.status === "confirmed" ? <Mark outcome="passed" /> : d.status === "failed" ? <Mark outcome="failed" /> : <Mark outcome="unknown" />}
                    <div className="grow">
                      <div style={{ fontWeight: 560, overflowWrap: "anywhere" }}>{d.doc_type ? t(`k.${d.doc_type}`) : d.file_name}</div>
                      <div className="tiny dot-sep">
                        <span>{d.file_name}</span><span>{t(`docs.s.${d.status}`)}</span>
                        {d.expiry && <span style={{ color: d.expiry.state === "ok" ? undefined : "var(--no)" }}>{t("docs.expires", { date: date(d.expiry.on) })}</span>}
                      </div>
                      {d.error && <p className="small" style={{ color: "var(--no)" }}>{d.error}</p>}
                    </div>
                  </div>
                  <div className="row nowrap">
                    {(d.status === "needs_review" || d.status === "confirmed") && <button className={`btn sm ${d.status === "confirmed" ? "quiet" : ""}`} onClick={() => setOpen(d)}>{t(d.status === "confirmed" ? "docs.review" : "docs.s.needs_review")}</button>}
                    <button className="icon-btn" aria-label={`${t("common.delete")}: ${d.file_name}`} onClick={() => setRemoving(d)}><Trash2 size={17} aria-hidden /></button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Async>
      )}
      {open && <Review doc={open} onClose={() => setOpen(null)} onDone={() => void reload()} />}
      {removing && <Confirm title={t("common.delete")} body={t("docs.delete_q")} action={t("common.delete")} onClose={() => setRemoving(null)} onConfirm={() => void attempt(async () => { await del(`/documents/${removing.id}`); await reload(); })} />}
    </div>
  );
}
