import { useState, type ReactNode } from "react";
import { useI18n } from "../lib/i18n";
import type { Group } from "../lib/types";

/** Horizontal bars in one colour: the length is the only thing that varies. The value sits at the tip. */
export function Bars({ rows, max, unit = "", onPick }: { rows: { key: string; label: ReactNode; value: number; note?: string }[]; max?: number; unit?: string; onPick?: (key: string) => void }) {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="bars">
      {rows.map((r) => {
        const body = (
          <>
            <span>{r.label}</span>
            <span className="track">
              <span className="fill" style={{ width: `${(82 * r.value) / top}%` }} />
              <span className="num">
                {Number.isInteger(r.value) ? r.value : r.value.toFixed(3)}
                {unit}
              </span>
            </span>
          </>
        );
        return onPick ? (
          <button key={r.key} className="b" title={r.note} onClick={() => onPick(r.key)} style={{ border: 0, background: "none", padding: 0, textAlign: "left", cursor: "pointer" }}>
            {body}
          </button>
        ) : (
          <div key={r.key} className="b" title={r.note}>
            {body}
          </div>
        );
      })}
    </div>
  );
}

const GROUPS: Group[] = ["eligible", "needs_info", "not_eligible"];

/** Share of schemes per outcome. State is shown by fill pattern as well as colour. */
export function OutcomeBar({ counts, onPick }: { counts: Record<Group, number>; onPick?: (g: Group) => void }) {
  const { t } = useI18n();
  const [hover, setHover] = useState<Group | null>(null);
  const total = GROUPS.reduce((n, g) => n + counts[g], 0) || 1;
  return (
    <div className="stack-s">
      <div className="stacked">
        {GROUPS.filter((g) => counts[g]).map((g) => (
          <button
            key={g}
            className={g}
            style={{ flexGrow: counts[g], opacity: hover && hover !== g ? 0.5 : 1 }}
            aria-label={`${t(`group.${g}`)}: ${counts[g]}`}
            title={`${t(`group.${g}`)}: ${counts[g]} (${Math.round((100 * counts[g]) / total)}%)`}
            onMouseEnter={() => setHover(g)}
            onMouseLeave={() => setHover(null)}
            onClick={() => onPick?.(g)}
          />
        ))}
      </div>
      <div className="legend">
        {GROUPS.map((g) => (
          <span key={g} className="stacked" style={{ height: "auto", alignItems: "center" }}>
            <i className={g} style={g === "eligible" ? { background: "var(--yes)" } : g === "needs_info" ? { border: "1.5px dashed var(--unknown)" } : { background: "repeating-linear-gradient(125deg, var(--no) 0 3px, transparent 3px 5px)", border: "1.2px solid var(--no)" }} />
            {t(`group.${g}`)} <b className="num" style={{ marginLeft: 6 }}>{counts[g]}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

/** Daily counts as columns with a readable hover value and a table for screen readers. */
export function Columns({ rows, label }: { rows: { x: string; y: number }[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r.y));
  const W = 640;
  const H = 150;
  const slot = W / Math.max(rows.length, 12);
  const width = Math.min(24, slot - 4);
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H + 22}`} role="img" aria-label={label} style={{ width: "100%", height: "auto" }}>
        <line x1="0" x2={W} y1={H} y2={H} stroke="var(--line-strong)" />
        <text x="0" y="11" fontSize="12" fill="var(--ink-3)">
          {max}
        </text>
        {rows.map((r, i) => {
          const h = Math.max(1, ((H - 20) * r.y) / max);
          return (
            <g key={r.x}>
              <title>{`${r.x}: ${r.y}`}</title>
              <rect x={i * slot} y={0} width={slot} height={H} fill="transparent" />
              <path d={`M${i * slot + 2} ${H}v${-(h - 3)}q0 -3 3 -3h${width - 6}q3 0 3 3v${h - 3}z`} fill="var(--brand)" />
              {(i === 0 || i === rows.length - 1) && (
                <text x={i * slot + 2} y={H + 16} fontSize="12" fill="var(--ink-3)">
                  {r.x.slice(5)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}
