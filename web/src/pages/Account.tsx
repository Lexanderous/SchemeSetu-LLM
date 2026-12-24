import { Download } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { Confirm, Note } from "../components/ui";
import { del, get, post } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp } from "../lib/store";
import type { User } from "../lib/types";

export function Account() {
  const { t } = useI18n();
  const { user, setUser, attempt, meta } = useApp();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"register" | "login">(user?.is_guest ? "register" : "login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const signedIn = user && !user.is_guest;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      setUser(await post<User>(`/auth/${mode}`, mode === "login" ? { email: form.email, password: form.password } : form));
      navigate("/dashboard");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const download = () => attempt(async () => {
    const blob = new Blob([JSON.stringify(await get("/me/export"), null, 2)], { type: "application/json" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: "schemesetu-my-data.json" });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  return (
    <div className="page">
      <h1>{t("nav.account")}</h1>
      {meta?.engine.demo && <Note><span lang="en">This demo runs entirely in your browser. Everything you enter stays in this tab and disappears when you close or reload it.</span></Note>}
      <div className="halves">
        {signedIn ? (
          <section className="panel stack">
            <div><h2>{user.name || user.email}</h2><p className="muted small">{user.email}</p></div>
            <button className="btn quiet" style={{ justifySelf: "start" }} onClick={() => void attempt(async () => { await post("/auth/logout"); setUser(null); navigate("/"); })}>{t("acc.signout")}</button>
          </section>
        ) : (
          <section className="panel stack">
            {user && mode === "register" && <Note><strong>{t("acc.guest")}.</strong> {t("acc.guest_body")}</Note>}
            <h2>{t(mode === "login" ? "acc.signin" : "acc.create")}</h2>
            <form className="stack" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
              {mode === "register" && <div className="field"><label htmlFor="nm">{t("acc.name")}</label><input id="nm" className="input" autoComplete="name" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>}
              <div className="field"><label htmlFor="em">{t("acc.email")}</label><input id="em" className="input" type="email" autoComplete="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
              <div className="field"><label htmlFor="pw">{t("acc.password")}</label><input id="pw" className="input" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={mode === "login" ? 1 : 10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />{mode === "register" && <span className="hint">{t("acc.password_hint")}</span>}</div>
              {error && <Note kind="bad">{error}</Note>}
              <button className="btn" disabled={busy}>{t(mode === "login" ? "acc.signin" : "acc.create")}</button>
            </form>
            <button className="btn ghost sm" style={{ justifySelf: "start" }} onClick={() => { setError(null); setMode(mode === "login" ? "register" : "login"); }}>{t(mode === "login" ? "acc.create" : "acc.have")}</button>
          </section>
        )}
        {user && (
          <section className="panel stack">
            <h2>{t("acc.data")}</h2>
            <button className="btn quiet" onClick={() => void download()}><Download size={17} aria-hidden /> {t("acc.export")}</button>
            <button className="btn danger" onClick={() => setRemoving(true)}>{t("acc.delete")}</button>
          </section>
        )}
      </div>
      {removing && <Confirm title={t("acc.delete")} body={t("acc.delete_q")} action={t("common.delete")} onClose={() => setRemoving(false)} onConfirm={() => void attempt(async () => { await del("/me"); setUser(null); navigate("/"); })} />}
    </div>
  );
}
