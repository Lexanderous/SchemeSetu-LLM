import { BadgeCheck, ClipboardPlus, MapPin } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { post } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useApp } from "../lib/store";
import type { Application, Condition, Group, Result, SchemeCard as Card, Trace } from "../lib/types";
import { Bridge, Mark, Verdict } from "./ui";

export const shortName = (name: string) => name.split(":")[0];

export function Origin({ level, state }: { level: string; state: string | null }) {
  const { t } = useI18n();
  return (
    <span className="tag">
      {state ? <MapPin size={14} aria-hidden /> : <BadgeCheck size={14} aria-hidden />}
      {level === "state" && state ? t(`s.${state}`) : t("card.central")}
    </span>
  );
}

export function TrackButton({ schemeId, small = false }: { schemeId: string; small?: boolean }) {
  const { t } = useI18n();
  const { ensureUser, attempt } = useApp();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  return (
    <button
      className={`btn quiet ${small ? "sm" : ""}`}
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        const app = await attempt(async () => {
          await ensureUser();
          return post<Application>("/applications", { scheme_id: schemeId });
        });
        setBusy(false);
        if (app) navigate(`/applications/${app.id}`);
      }}
    >
      <ClipboardPlus size={16} aria-hidden /> {t("card.track")}
    </button>
  );
}

/** Card for a scheme that has been checked against the profile. */
export function ResultCard({ r, children }: { r: Result; children?: ReactNode }) {
  const { t } = useI18n();
  return (
    <article className="card">
      <div className="stack-s">
        <div className="row-between">
          <Verdict group={r.group} />
          <span className="row">
            {r.is_new && <span className="tag new">{t("card.new")}</span>}
            <Origin level={r.level} state={r.state} />
          </span>
        </div>
        <h3>
          <Link to={`/schemes/${r.scheme_id}`}>{r.name}</Link>
        </h3>
      </div>
      <div className="stack-s">
        <p className="muted small" lang="en">
          {r.summary}
        </p>
        {r.group === "needs_info" && <p className="small">{t("card.missing", { fields: r.missing_fields.map((f) => t(`f.${f}`)).join(", ") })}</p>}
        {r.later_age !== null && <p className="small">{t("card.later", { age: r.later_age })}</p>}
      </div>
      <div className="stack-s">
        <Bridge spans={r.conditions} />
        <div className="row-between actions">
          <Link className="btn ghost sm" to={`/explain?scheme=${r.scheme_id}`}>
            {t("card.why")}
          </Link>
          {r.group !== "not_eligible" && <TrackButton schemeId={r.scheme_id} small />}
          {children}
        </div>
      </div>
    </article>
  );
}

/** Card in the catalogue. Shows the person's result when there is one. */
export function CatalogCard({ s, group, names }: { s: Card; group?: Group; names?: Record<string, string> }) {
  const { t, date } = useI18n();
  const closed = s.status !== "active";
  return (
    <article className={`card ${closed ? "closed" : ""}`}>
      <div className="stack-s">
        <div className="row-between">
          <Origin level={s.level} state={s.state} />
          {closed ? <span className="tag box">{t("card.closed")}</span> : s.is_new ? <span className="tag new">{t("card.new")}</span> : null}
        </div>
        <h3>
          <Link to={`/schemes/${s.scheme_id}`}>{s.name}</Link>
        </h3>
      </div>
      <div className="stack-s">
        <p className="muted small" lang="en">
          {s.summary}
        </p>
        {closed && s.superseded_by && names?.[s.superseded_by] && (
          <p className="small">{t("card.replaced", { name: shortName(names[s.superseded_by]) })}</p>
        )}
      </div>
      <div className="row-between tiny">
        <span className="dot-sep">
          {s.categories.slice(0, 2).map((c) => (
            <span key={c}>{t(`c.${c}`)}</span>
          ))}
        </span>
        {group ? <Verdict group={group} /> : <span>{t("scheme.checked", { date: date(s.last_verified_on) })}</span>}
      </div>
    </article>
  );
}

export function ConditionList({ items }: { items: Condition[] }) {
  const { t, value, condition } = useI18n();
  return (
    <ul className="list">
      {items.map((c, i) => (
        <li key={i} className="row nowrap" style={{ alignItems: "flex-start", gap: 11, opacity: c.needed ? 1 : 0.6 }}>
          <Mark outcome={c.outcome} />
          <div className="grow">
            <div>{condition(c)}</div>
            <div className="tiny">
              {c.needed ? (c.observed !== null ? t("ex.you", { value: value(c.field, c.observed) }) : t("state.unknown")) : t("ex.not_needed")}
            </div>
          </div>
          <span className="tiny">{t("ex.clause", { n: c.section })}</span>
        </li>
      ))}
    </ul>
  );
}

const OUTCOME = { true: "passed", false: "failed", unknown: "unknown" } as const;
const FLIP = { true: "false", false: "true", unknown: "unknown" } as const;

/** Interactive proof tree. Every branch opens to the clause that supports it. */
export function ProofTree({ node, negated = false, idle = false, technical = false, depth = 0 }: { node: Trace; negated?: boolean; idle?: boolean; technical?: boolean; depth?: number }) {
  const { t, value, condition } = useI18n();
  const [open, setOpen] = useState(node.type !== "condition" && depth < 3);
  // "must not be true" is folded into the condition it wraps, which reads the way a person would say it
  if (node.type === "not" && !technical)
    return <ProofTree node={node.children[0]} negated={!negated} idle={idle} technical={technical} depth={depth} />;
  const status = OUTCOME[negated ? FLIP[node.status] : node.status];
  const settled = node.type === "any" && node.status === "true";
  const label =
    node.type === "condition"
      ? condition({ field: node.field!, op: node.op!, expected: node.expected!, negated })
      : t(`ex.${node.type}`);
  return (
    <div>
      <button className={`node ${idle ? "idle" : ""}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Mark outcome={status} />
        <span className="grow">
          <span style={{ fontWeight: node.type === "condition" ? 450 : 620 }}>{label}</span>
          {node.type === "condition" && (
            <span className="tiny"> {node.observed !== null ? t("ex.you", { value: value(node.field!, node.observed) }) : t("state.unknown")}</span>
          )}
          {idle && <span className="tiny"> ({t("ex.not_needed")})</span>}
          {technical && node.type === "condition" && (
            <span className="mono tiny" style={{ display: "block" }}>
              {node.field} {node.op} {JSON.stringify(node.expected)} {"->"} {node.status}
            </span>
          )}
        </span>
      </button>
      {open && node.type === "condition" && (
        <p className="quote" lang="en" style={{ margin: "4px 0 6px 35px" }}>
          {node.quote} <span className="tiny">({t("ex.clause", { n: node.section! })})</span>
        </p>
      )}
      {open && node.children.length > 0 && (
        <ul>
          {node.children.map((c, i) => (
            <li key={i}>
              <ProofTree
                node={c}
                negated={node.type === "not" ? !negated : negated}
                idle={idle || (settled && c.status !== "true")}
                technical={technical}
                depth={depth + 1}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Tree(props: { node: Trace; technical?: boolean }) {
  return (
    <div className="tree">
      <ProofTree {...props} />
    </div>
  );
}
