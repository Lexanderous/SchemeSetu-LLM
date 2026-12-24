import { AlertTriangle, Check, Info, Minus, X, type LucideIcon } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useI18n } from "../lib/i18n";
import type { Loaded } from "../lib/store";
import type { Fact, Group, Outcome } from "../lib/types";

export function Mark({ outcome }: { outcome: Outcome }) {
  const { t } = useI18n();
  const Icon = { passed: Check, failed: X, unknown: Minus }[outcome];
  return (
    <span className={`mark ${outcome}`} role="img" aria-label={t(`state.${outcome}`)}>
      <Icon size={12} strokeWidth={3} aria-hidden />
    </span>
  );
}

const GROUP_OUTCOME: Record<Group, Outcome> = { eligible: "passed", needs_info: "unknown", not_eligible: "failed" };

export function Verdict({ group }: { group: Group }) {
  const { t } = useI18n();
  return (
    <span className={`verdict ${group}`}>
      <Mark outcome={GROUP_OUTCOME[group]} />
      {t(`group.${group}`)}
    </span>
  );
}

/** The signature mark: one span per condition. Complete when everything needed is met. */
export function Bridge({ spans, big = false }: { spans: { outcome: Outcome; needed: boolean }[]; big?: boolean }) {
  const { t } = useI18n();
  const shown = spans.filter((s) => s.needed);
  const count = (o: Outcome) => shown.filter((s) => s.outcome === o).length;
  const state = count("failed") ? "broken" : count("unknown") ? "open" : "complete";
  return (
    <div
      className={`bridge ${big ? "big" : ""} ${state}`}
      role="img"
      aria-label={t("bridge.label", { passed: count("passed"), total: shown.length, failed: count("failed"), unknown: count("unknown") })}
    >
      {big && (
        <svg className="arch" viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden>
          <path d="M0 40C20 -8 80 -8 100 40" />
        </svg>
      )}
      {shown.map((s, i) => (
        <i key={i} className={s.outcome} />
      ))}
    </div>
  );
}

export function Note({ kind = "info", children }: { kind?: "info" | "warn" | "bad"; children: ReactNode }) {
  const Icon = kind === "info" ? Info : AlertTriangle;
  return (
    <div className={`note ${kind}`} role={kind === "bad" ? "alert" : undefined}>
      <Icon size={17} aria-hidden />
      <div>{children}</div>
    </div>
  );
}

export function Empty({ icon: Icon, title, body, children }: { icon: LucideIcon; title: string; body?: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <span className="icon">
        <Icon size={24} aria-hidden />
      </span>
      <h2>{title}</h2>
      {body && <p>{body}</p>}
      {children}
    </div>
  );
}

export function Skeleton({ lines = 3, height = 18 }: { lines?: number; height?: number }) {
  return (
    <div className="stack-s" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton" style={{ height, width: `${100 - ((i * 13) % 40)}%` }} />
      ))}
    </div>
  );
}

/** Shows a skeleton, an error with a retry, or the loaded content. */
export function Async<T>({ load, children, lines = 6 }: { load: Loaded<T>; children: (data: T) => ReactNode; lines?: number }) {
  const { t } = useI18n();
  if (load.data !== null) return <>{children(load.data)}</>;
  if (load.error)
    return (
      <div className="panel stack-s">
        <Note kind="bad">
          <strong>{t("common.error")}.</strong> {load.error}
        </Note>
        <button className="btn quiet" onClick={() => void load.reload()} style={{ justifySelf: "start" }}>
          {t("common.retry")}
        </button>
      </div>
    );
  return <Skeleton lines={lines} height={26} />;
}

export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: { id: T; label: string; count?: number }[]; value: T; onChange: (id: T) => void; label: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (delta: number) => {
    const i = tabs.findIndex((x) => x.id === value);
    const to = tabs[(i + delta + tabs.length) % tabs.length].id;
    onChange(to);
    refs.current[to]?.focus();
  };
  return (
    <div
      className="tabs"
      role="tablist"
      aria-label={label}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") move(1);
        if (e.key === "ArrowLeft") move(-1);
      }}
    >
      {tabs.map((x) => (
        <button
          key={x.id}
          ref={(el) => void (refs.current[x.id] = el)}
          role="tab"
          aria-selected={x.id === value}
          tabIndex={x.id === value ? 0 : -1}
          onClick={() => onChange(x.id)}
        >
          {x.label}
          {x.count !== undefined && <span className="count num">{x.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Modal dialog: keeps focus inside, closes on Escape and on a click outside, returns focus afterwards. */
export function Dialog({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const { t } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  const id = useId();
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const focusable = () =>
      [...box.current!.querySelectorAll<HTMLElement>("a[href],button:not(:disabled),input,select,textarea,[tabindex='0']")];
    (box.current!.querySelector<HTMLElement>("[data-autofocus]") ?? box.current!).focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close.current();
      if (e.key !== "Tab") return;
      const all = focusable();
      const first = all[0];
      const last = all[all.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === box.current)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      before?.focus();
    };
  }, []);
  return createPortal(
    <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} className={`dialog ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1}>
        <div className="row-between nowrap" style={{ marginBottom: 14 }}>
          <h2 id={id}>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label={t("common.close")}>
            <X size={20} aria-hidden />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function Confirm({ title, body, action, onConfirm, onClose }: { title: string; body?: string; action: string; onConfirm: () => void; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <Dialog title={title} onClose={onClose}>
      <div className="stack">
        {body && <p className="muted">{body}</p>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn quiet" onClick={onClose} data-autofocus>
            {t("common.cancel")}
          </button>
          <button
            className="btn danger"
            onClick={() => {
              onConfirm();
              onClose();
            }}
          >
            {action}
          </button>
        </div>
      </div>
    </Dialog>
  );
}

const ENUMS: Record<string, string[]> = {
  gender: ["female", "male", "transgender"],
  residence: ["rural", "urban"],
  social_category: ["general", "obc", "sc", "st"],
  occupation: ["farmer", "unorganised_worker", "street_vendor", "salaried", "self_employed", "student", "unemployed", "retired", "homemaker"],
  marital_status: ["single", "married", "widowed", "divorced"],
  education_level: ["none", "school", "post_matric", "graduate"],
};
export const NUMERIC: Record<string, { max: number; step: string }> = {
  age: { max: 120, step: "1" },
  annual_income: { max: 1e9, step: "1" },
  land_holding_hectares: { max: 100000, step: "any" },
  disability_percent: { max: 100, step: "1" },
  num_children: { max: 20, step: "1" },
  school_class: { max: 13, step: "1" },
};

/** Input for one profile fact. Choices save at once; numbers and states wait for a decision. */
export function FactInput({ field, value, onChange, states, id }: { field: string; value: Fact | undefined; onChange: (v: Fact) => void; states: string[]; id?: string }) {
  const { t, value: show } = useI18n();
  if (field === "state")
    return (
      <select id={id} className="input" value={value === undefined ? "" : String(value)} onChange={(e) => e.target.value && onChange(e.target.value)}>
        <option value="" disabled>
          {t("disc.state")}
        </option>
        {[...states].sort().map((s) => (
          <option key={s} value={s}>
            {show("state", s)}
          </option>
        ))}
      </select>
    );
  if (field in NUMERIC) {
    const { max, step } = NUMERIC[field];
    return (
      <input
        id={id}
        className="input num"
        type="number"
        inputMode={step === "1" ? "numeric" : "decimal"}
        min={0}
        max={max}
        step={step}
        defaultValue={value === undefined ? "" : String(value)}
        key={String(value)}
        onBlur={(e) => {
          const raw = e.target.value;
          if (raw !== "" && raw !== String(value) && e.target.validity.valid) onChange(Number(raw));
        }}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      />
    );
  }
  const options: Fact[] = field in ENUMS ? ENUMS[field] : [true, false];
  return (
    <div className="choices" role="radiogroup" aria-label={t(`f.${field}`)}>
      {options.map((o) => (
        <button key={String(o)} type="button" role="radio" aria-checked={value === o} className="choice" onClick={() => onChange(o)}>
          {show(field, o)}
        </button>
      ))}
    </div>
  );
}
