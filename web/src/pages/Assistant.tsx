import { ArrowUp, ExternalLink, Menu, MessageSquareText, Paperclip, Plus, Trash2 } from "lucide-react";
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { shortName } from "../components/scheme";
import { Bridge, Confirm, Note, Verdict } from "../components/ui";
import { del, get, post, put, stream } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp, useLoad } from "../lib/store";
import type { Citation, Facts, Message, SchemeCard } from "../lib/types";

interface Listed { id: string; title: string; scheme_id: string | null; updated_at: string }

/** Paragraphs and bullets with clickable citation numbers. Text is rendered as text, never as HTML. */
export function Prose({ text, onCite, open }: { text: string; onCite: (n: number) => void; open: number | null }) {
  const { t } = useI18n();
  const inline = (s: string): ReactNode =>
    s.split(/(\[\d+\])/).map((part, i) => {
      const n = /^\[(\d+)\]$/.exec(part)?.[1];
      return n ? (
        <button key={i} className="cite" aria-expanded={open === Number(n)} aria-label={`${t("scheme.sources")} ${n}`} onClick={() => onCite(Number(n))}>{n}</button>
      ) : <Fragment key={i}>{part.replace(/\*\*/g, "")}</Fragment>;
    });
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = () => {
    if (bullets.length) blocks.push(<ul key={blocks.length}>{bullets.map((b, i) => <li key={i}>{inline(b)}</li>)}</ul>);
    bullets = [];
  };
  for (const line of text.split("\n")) {
    if (/^\s*[-*\u2022]\s+/.test(line)) bullets.push(line.replace(/^\s*[-*\u2022]\s+/, ""));
    else {
      flush();
      if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line)}</p>);
    }
  }
  flush();
  return <div className="prose">{blocks}</div>;
}

function SourcePreview({ c }: { c: Citation }) {
  const { t, date } = useI18n();
  return (
    <div className="panel stack-s" style={{ padding: 14 }}>
      <p className="quote" lang={c.source.reliability === "summary" ? "en" : undefined}>{c.text}</p>
      <div className="row-between small">
        <span>{c.source.title}{c.section && `, ${t("ex.clause", { n: c.section })}`}{c.page && `, p. ${c.page}`}</span>
        {c.source.url && <a href={c.source.url} target="_blank" rel="noopener noreferrer">{t("common.official")} <ExternalLink size={13} aria-hidden /></a>}
      </div>
      {c.source.last_verified_on && <span className="tiny">{t("scheme.checked", { date: date(c.source.last_verified_on) })}</span>}
    </div>
  );
}

function Reply({ m, onAsk }: { m: Message; onAsk: (q: string) => void }) {
  const { t, value } = useI18n();
  const { attempt } = useApp();
  const [cite, setCite] = useState<number | null>(null);
  const [facts, setFacts] = useState<Facts>(m.meta?.proposed_facts ?? {});
  const [show, setShow] = useState(false);
  const meta = m.meta;
  const shown = meta?.citations.find((c) => c.n === cite);
  return (
    <div className="msg assistant">
      {meta?.discovery && <p>{t(meta.verdicts.length ? "chat.discovery" : "chat.need_facts")} {!meta.verdicts.length && <Link to="/start">{t("land.cta")}</Link>}</p>}
      {meta?.verdicts.map((v) => (
        <div key={v.scheme_id} className="panel stack-s" style={{ padding: 14 }}>
          <div className="row-between"><Link to={`/schemes/${v.scheme_id}`} style={{ fontWeight: 600 }} lang="en">{shortName(v.name)}</Link><Verdict group={v.group} /></div>
          <Bridge spans={v.conditions} />
          {v.missing_fields.length > 0 && <p className="small">{t("card.missing", { fields: v.missing_fields.map((f) => t(`f.${f}`)).join(", ") })} <Link to="/start">{t("scheme.answer_missing")}</Link></p>}
          <span className="tiny">{t("chat.p.engine")}</span>
        </div>
      ))}
      {meta?.status_notes.map((n) => (
        <Note key={n.scheme_id} kind="warn"><span lang="en">{n.note}</span>{n.successor && <> <Link to={`/schemes/${n.successor}`}>{t("scheme.related")}</Link></>}</Note>
      ))}
      {m.content && <Prose text={m.content} open={cite} onCite={(n) => setCite(cite === n ? null : n)} />}
      {shown && <SourcePreview c={shown} />}
      {meta?.conflicts.map((c, i) => <Note key={i} kind="warn">{t("chat.conflict", { field: `${t(`f.${c.field}`)} (${c.values.map((v) => value(c.field, v)).join(" / ")})` })}</Note>)}
      {meta && Object.keys(facts).length > 0 && (
        <div className="note" style={{ display: "grid" }}>
          <span>{t("chat.facts")}</span>
          <div className="row">
            {Object.entries(facts).map(([f, v]) => <span key={f} className="tag box">{t(`f.${f}`)}: {value(f, v)}</span>)}
          </div>
          <div className="row">
            <button className="btn sm" onClick={async () => { if (await attempt(() => put("/profile", { facts, source: "user" }), t("prof.saved"))) setFacts({}); }}>{t("common.save")}</button>
            <button className="btn ghost sm" onClick={() => setFacts({})}>{t("common.no")}</button>
          </div>
        </div>
      )}
      {meta && (
        <div className="row small">
          {meta.follow_ups.map((f) => <button key={f.intent} className="choice" style={{ minHeight: 36, fontSize: 14.5 }} onClick={() => onAsk(t(`chat.f.${f.intent}`))}>{t(`chat.f.${f.intent}`)}</button>)}
        </div>
      )}
      {meta && meta.supported && (
        <div className="row tiny">
          {meta.provenance !== "none" && <span>{t(`chat.p.${meta.provenance}`)}</span>}
          <button className="btn ghost sm" style={{ fontSize: 13, minHeight: 28 }} aria-expanded={show} onClick={() => setShow(!show)}>{t("chat.technical")}</button>
        </div>
      )}
      {show && meta && (
        <div className="panel table-wrap" style={{ padding: 14 }} lang="en">
          <dl className="small stack-s">
            <div className="row-between"><dt className="muted">Search query</dt><dd>{meta.technical.query}</dd></div>
            <div className="row-between"><dt className="muted">Model</dt><dd className="mono">{meta.technical.model ?? "none, passages quoted directly"}</dd></div>
            <div className="row-between"><dt className="muted">Retrieval</dt><dd className="mono">{Object.values(meta.technical.engine).join(" + ")}</dd></div>
            <div className="row-between"><dt className="muted">Time</dt><dd className="num">{meta.technical.total_ms} ms</dd></div>
            {meta.removed_sentences > 0 && <div className="row-between"><dt className="muted">Sentences removed by the fact check</dt><dd>{meta.removed_sentences}</dd></div>}
          </dl>
          <table style={{ marginTop: 10 }}>
            <thead><tr><th>Scheme</th><th>Clause</th><th className="num">Meaning rank</th><th className="num">Word rank</th><th className="num">Final score</th></tr></thead>
            <tbody>{meta.technical.candidates.map((c) => <tr key={c.chunk_id}><td className="mono">{c.scheme_id}</td><td>{c.section}</td><td className="num">{c.ranks.dense ?? "-"}</td><td className="num">{c.ranks.sparse ?? "-"}</td><td className="num">{c.score.toFixed(3)}</td></tr>)}</tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function AssistantPage() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const { t, lang } = useI18n();
  const { ensureUser, attempt, user } = useApp();
  const navigate = useNavigate();
  const list = useLoad<Listed[]>(user ? "/conversations" : null);
  const catalog = useLoad<{ schemes: SchemeCard[] }>("/catalog");
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [partial, setPartial] = useState<string | null>(null);
  const [aside, setAside] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const current = useRef<string | null>(null);
  const autoAsked = useRef(false);
  const pinned = params.get("scheme");
  const pinnedName = catalog.data?.schemes.find((s) => s.scheme_id === pinned)?.name;

  useEffect(() => {
    if (!id) { if (!autoAsked.current) setMessages([]); current.current = null; return; }
    if (current.current === id) return; // this tab just created it and already holds the messages
    current.current = id;
    void attempt(async () => setMessages((await get<{ messages: Message[] }>(`/conversations/${id}`)).messages));
  }, [id, attempt]);
  useEffect(() => {
    // Keep the latest question at the top so a long answer is read from its start
    const asked = bottom.current?.parentElement?.querySelectorAll(".msg.user");
    asked?.[asked.length - 1]?.scrollIntoView({ block: "start" });
  }, [messages, partial]);

  const ask = useCallback(async (text: string) => {
    const question = text.trim();
    if (!question || partial !== null) return;
    setDraft("");
    setMessages((m) => [...m, { id: `u${m.length}`, role: "user", content: question, meta: null }]);
    setPartial("");
    await attempt(async () => {
      await ensureUser();
      let cid = current.current;
      if (!cid) {
        cid = (await post<{ id: string }>("/conversations", { scheme_id: pinned })).id;
        current.current = cid;
      }
      let text = "";
      await stream(`/conversations/${cid}/messages`, { text: question, language: lang }, (e) => {
        if (e.event === "token") setPartial((text += e.text));
        if (e.event === "final") setMessages((m) => [...m, { id: e.id, role: "assistant", content: e.content, meta: e.meta }]);
      });
      navigate(`/assistant/${cid}`, { replace: true });
      void list.reload();
    });
    setPartial(null);
  }, [partial, attempt, ensureUser, pinned, lang, navigate, list]);

  useEffect(() => {
    const q = params.get("q");
    if (q && !autoAsked.current) {
      autoAsked.current = true;
      setParams({}, { replace: true });
      void ask(q);
    }
  }, [params, ask, setParams]);

  const fresh = () => { autoAsked.current = false; current.current = null; setMessages([]); setAside(false); navigate("/assistant"); };
  return (
    <div className="chat">
      <aside className={aside ? "open" : ""} aria-label={t("chat.history")}>
        <button className="btn quiet" onClick={fresh}><Plus size={17} aria-hidden /> {t("chat.new")}</button>
        <ul className="history">
          {list.data?.filter((c) => c.title).map((c) => (
            <li key={c.id} className={c.id === id ? "on" : ""}>
              <button onClick={() => { setAside(false); navigate(`/assistant/${c.id}`); }}>{c.title}</button>
              <button className="icon-btn" aria-label={`${t("common.delete")}: ${c.title}`} onClick={() => setRemoving(c.id)}><Trash2 size={15} aria-hidden /></button>
            </li>
          ))}
        </ul>
      </aside>
      <section className="thread" aria-label={t("nav.assistant")}>
        <div className="messages" onClick={() => aside && setAside(false)}>
          <button className="btn quiet sm" style={{ alignSelf: "flex-start" }} onClick={() => setAside(true)} data-mobile><Menu size={16} aria-hidden /> {t("chat.history")}</button>
          {messages.length === 0 && partial === null && (
            <div className="stack" style={{ maxWidth: 620, margin: "auto 0" }}>
              <h1><MessageSquareText size={26} aria-hidden style={{ verticalAlign: -4, marginRight: 8, color: "var(--brand)" }} />{pinnedName ? <span lang="en">{shortName(pinnedName)}</span> : t("chat.empty_title")}</h1>
              <p className="muted">{t("chat.empty_body")}</p>
              <div className="choices">
                {["eligibility", "documents", "benefits", "apply"].map((k) => {
                  const text = pinned ? t(`chat.f.${k}`) : `${shortName({ eligibility: "PM-JAY", documents: "Kanyashree", benefits: "VB-G RAM G", apply: "Annapurna Yojana" }[k]!)}: ${t(`chat.f.${k}`)}`;
                  return <button key={k} className="choice" onClick={() => void ask(text)}>{text}</button>;
                })}
              </div>
            </div>
          )}
          {messages.map((m) => m.role === "user" ? <div key={m.id} className="msg user">{m.content}</div> : <Reply key={m.id} m={m} onAsk={(q) => void ask(q)} />)}
          {partial !== null && (
            <div className="msg assistant" aria-live="polite" aria-busy="true">
              {partial ? <Prose text={partial} open={null} onCite={() => undefined} /> : <span className="typing" role="status" aria-label="..."><i /><i /><i /></span>}
            </div>
          )}
          <div ref={bottom} />
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); void ask(draft); }}>
          <textarea rows={1} aria-label={t("chat.placeholder")} placeholder={t("chat.placeholder")} value={draft} maxLength={1000}
            onChange={(e) => { setDraft(e.target.value); e.target.style.height = "auto"; e.target.style.height = `${e.target.scrollHeight}px`; }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void ask(draft); } }} />
          <div className="row-between nowrap">
            <Link className="btn ghost sm" to="/documents"><Paperclip size={16} aria-hidden /> {t("chat.attach")}</Link>
            <button className="btn sm" disabled={!draft.trim() || partial !== null} aria-label={t("chat.send")}><ArrowUp size={18} aria-hidden /></button>
          </div>
        </form>
      </section>
      {removing && <Confirm title={t("common.delete")} body={list.data?.find((c) => c.id === removing)?.title} action={t("common.delete")} onClose={() => setRemoving(null)} onConfirm={() => void attempt(async () => { await del(`/conversations/${removing}`); if (removing === id) fresh(); await list.reload(); })} />}
    </div>
  );
}
