import { AlertOctagon, AlertTriangle, CheckCircle2, CircleDashed, Clock3, Info, PencilLine, XCircle } from "lucide-react";
import { ReactNode, useState } from "react";
import type { Flag, Severity } from "../api";
import { BUCKET_COLORS, initials, SLEEVE_COLORS, SLEEVE_ORDER, SLEEVE_SHORT } from "../fmt";

// ---------------------------------------------------------------- layout
export function PageHeader({ title, sub, eyebrow, right }: { title: ReactNode; sub?: ReactNode; eyebrow?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-1">{eyebrow}</div>}
        <h1 className="text-[26px] font-semibold leading-tight tracking-tight text-ink">{title}</h1>
        {sub && <p className="mt-1 max-w-2xl text-sm text-ink-2">{sub}</p>}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

export function Card({ title, sub, right, children, className = "", pad = true }: {
  title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={`rounded-2xl border border-hair bg-white shadow-card ${pad ? "p-5" : ""} ${className}`}>
      {(title || right) && (
        <div className={`flex items-start justify-between gap-3 ${pad ? "mb-4" : "px-5 pb-3 pt-5"}`}>
          <div>
            {title && <h2 className="text-[15px] font-semibold text-ink">{title}</h2>}
            {sub && <p className="mt-0.5 text-xs text-ink-3">{sub}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, sub, icon, tone = "brand" }: {
  label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; tone?: "brand" | "neutral" | "good" | "warning" | "critical";
}) {
  const t = { brand: "bg-brand-50 text-brand-600", neutral: "bg-slate-100 text-ink-2", good: "bg-[#e7f6e7] text-[#006300]",
    warning: "bg-[#fff4dc] text-[#8a5a00]", critical: "bg-[#fbe9e9] text-[#a42a2a]" }[tone];
  return (
    <div className="flex items-start gap-3">
      {icon && <div className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${t}`}>{icon}</div>}
      <div className="min-w-0">
        <div className="text-xs font-medium text-ink-3">{label}</div>
        <div className="mt-0.5 text-[22px] font-semibold leading-tight tracking-tight text-ink">{value}</div>
        {sub && <div className="mt-0.5 text-xs text-ink-3">{sub}</div>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- status (colour + icon + label, never colour alone)
const SEV: Record<Severity, { cls: string; icon: ReactNode; label: string }> = {
  block: { cls: "bg-[#fbe9e9] text-[#a42a2a] ring-[#f2c4c4]", icon: <AlertOctagon size={12} />, label: "Block" },
  warn: { cls: "bg-[#fff4dc] text-[#7a4f00] ring-[#f6dc9c]", icon: <AlertTriangle size={12} />, label: "Warn" },
  info: { cls: "bg-slate-100 text-ink-2 ring-slate-200", icon: <Info size={12} />, label: "Info" },
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEV[severity];
  return <span className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold ring-1 ${s.cls}`}>{s.icon}{s.label}</span>;
}

export function FlagChip({ code, severity }: { code: string; severity: Severity }) {
  const s = SEV[severity];
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${s.cls}`} title={`${s.label}: ${code}`}>
      {s.icon}{code.replace(/_/g, " ").toLowerCase()}
    </span>
  );
}

export const STATUS_META: Record<string, { label: string; cls: string; dot: string; icon: ReactNode }> = {
  DRAFT: { label: "Draft", cls: "bg-slate-100 text-ink-2", dot: "#898781", icon: <CircleDashed size={13} /> },
  PENDING_REVIEW: { label: "In review", cls: "bg-[#fff4dc] text-[#7a4f00]", dot: "#fab219", icon: <Clock3 size={13} /> },
  CHANGES_REQUESTED: { label: "Changes requested", cls: "bg-[#fdeee7] text-[#9a4320]", dot: "#ec835a", icon: <PencilLine size={13} /> },
  APPROVED: { label: "Approved", cls: "bg-[#e7f6e7] text-[#006300]", dot: "#0ca30c", icon: <CheckCircle2 size={13} /> },
  REJECTED: { label: "Rejected", cls: "bg-[#fbe9e9] text-[#a42a2a]", dot: "#d03b3b", icon: <XCircle size={13} /> },
};

export function StatusBadge({ status }: { status: string }) {
  const m = STATUS_META[status] || STATUS_META.DRAFT;
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ${m.cls}`}>{m.icon}{m.label}</span>;
}

export function BucketPill({ bucket }: { bucket: string | null | undefined }) {
  if (!bucket) return null;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-slate-50 px-2.5 py-1 text-xs font-medium text-ink-2 ring-1 ring-hair">
      <span className="h-2 w-2 rounded-full" style={{ background: BUCKET_COLORS[bucket] }} />{bucket}
    </span>
  );
}

export function FlagItem({ f }: { f: Flag }) {
  const border = { block: "border-l-critical", warn: "border-l-warning", info: "border-l-slate-300" }[f.severity];
  return (
    <li className={`rounded-xl border border-l-4 border-hair ${border} bg-white p-3`}>
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={f.severity} />
        <code className="text-xs font-semibold text-ink">{f.code}</code>
        {f.goal && <span className="text-xs text-ink-3">· {f.goal}</span>}
      </div>
      <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{f.reason}</p>
      {f.sebi && (
        <a href={f.sebi.url} target="_blank" rel="noreferrer" className="mt-2 block rounded-lg bg-plane px-2.5 py-1.5 text-[11px] leading-relaxed text-brand-700 hover:bg-brand-50">
          {f.sebi.title}, p.{f.sebi.page}: “{f.sebi.excerpt.slice(0, 140)}…”
        </a>
      )}
    </li>
  );
}

// ---------------------------------------------------------------- controls
export function Button({ children, onClick, kind = "primary", disabled, type = "button", title, size = "md" }: {
  children: ReactNode; onClick?: () => void; kind?: "primary" | "secondary" | "danger" | "ghost"; disabled?: boolean;
  type?: "button" | "submit"; title?: string; size?: "sm" | "md";
}) {
  const k = {
    primary: "bg-brand-600 text-white shadow-sm hover:bg-brand-700 disabled:bg-slate-300 disabled:shadow-none",
    secondary: "bg-white text-ink ring-1 ring-hair hover:bg-plane disabled:text-ink-3",
    danger: "bg-white text-[#a42a2a] ring-1 ring-[#f2c4c4] hover:bg-[#fbe9e9] disabled:text-ink-3 disabled:ring-hair",
    ghost: "text-ink-2 hover:bg-slate-100",
  }[kind];
  const sz = size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-2 text-sm";
  return (
    <button type={type} title={title} disabled={disabled} onClick={onClick}
      className={`inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:cursor-not-allowed ${sz} ${k}`}>
      {children}
    </button>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode; count?: number }[] }) {
  return (
    <div className="inline-flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1">
      {items.map((it) => (
        <button key={it.value} onClick={() => onChange(it.value)}
          className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition ${value === it.value ? "bg-white font-medium text-ink shadow-card" : "text-ink-2 hover:text-ink"}`}>
          {it.label}
          {it.count !== undefined && <span className={`rounded-full px-1.5 text-[11px] font-semibold ${value === it.value ? "bg-brand-50 text-brand-700" : "bg-white/70 text-ink-3"}`}>{it.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <div className="flex items-start gap-2 rounded-xl border border-[#f2c4c4] bg-[#fbe9e9] px-3 py-2.5 text-sm text-[#a42a2a]">
      <AlertOctagon size={16} className="mt-0.5 shrink-0" />{error}
    </div>
  );
}

export function Empty({ children, icon }: { children: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-hair bg-surface px-6 py-10 text-center text-sm text-ink-3">
      {icon && <div className="text-ink-3">{icon}</div>}{children}
    </div>
  );
}

export function Avatar({ name, size = 40 }: { name: string; size?: number }) {
  return (
    <div className="grid shrink-0 place-items-center rounded-full bg-gradient-to-br from-brand-100 to-brand-200 font-semibold text-brand-800 ring-2 ring-white"
      style={{ width: size, height: size, fontSize: size * 0.36 }}>
      {initials(name)}
    </div>
  );
}

// ---------------------------------------------------------------- data marks
/** Part-to-whole bar for a client's fund mix: 2px surface gaps between segments, rounded ends, legend with values. */
export function AllocationBar({ mix, legend = true, height = 10 }: { mix: Record<string, number>; legend?: boolean; height?: number }) {
  const [hover, setHover] = useState<string | null>(null);
  const items = SLEEVE_ORDER.filter((s) => (mix[s] || 0) > 0.0005).map((s) => ({ s, w: mix[s] }));
  if (!items.length) return null;
  return (
    <div>
      <div className="flex w-full gap-[2px] overflow-hidden rounded-full" style={{ height }}>
        {items.map(({ s, w }) => (
          <div key={s} onMouseEnter={() => setHover(s)} onMouseLeave={() => setHover(null)} title={`${SLEEVE_SHORT[s]}: ${(w * 100).toFixed(0)}%`}
            className="h-full transition-opacity first:rounded-l-full last:rounded-r-full"
            style={{ width: `${w * 100}%`, background: SLEEVE_COLORS[s], opacity: hover && hover !== s ? 0.35 : 1 }} />
        ))}
      </div>
      {legend && (
        <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
          {items.map(({ s, w }) => (
            <span key={s} onMouseEnter={() => setHover(s)} onMouseLeave={() => setHover(null)}
              className={`inline-flex items-center gap-1 text-[11px] transition-opacity ${hover && hover !== s ? "opacity-40" : ""}`}>
              <span className="h-2 w-2 rounded-sm" style={{ background: SLEEVE_COLORS[s] }} />
              <span className="text-ink-2">{SLEEVE_SHORT[s]}</span><span className="num font-medium text-ink">{(w * 100).toFixed(0)}%</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

/** Single-value meter ring (a stat tile with a progress mark, not a pie). */
export function Ring({ value, max, label, sub, size = 92 }: { value: number; max: number; label: string; sub?: string; size?: number }) {
  const r = (size - 12) / 2, c = 2 * Math.PI * r, f = max ? Math.max(0, Math.min(1, value / max)) : 0;
  return (
    <div className="flex flex-col items-center text-center">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label}: ${value} of ${max}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#eceae4" strokeWidth={8} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1f7a70" strokeWidth={8} strokeLinecap="round"
          strokeDasharray={`${c * f} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
        <text x="50%" y="47%" textAnchor="middle" dominantBaseline="middle" className="fill-ink text-[19px] font-semibold">{value}</text>
        <text x="50%" y="66%" textAnchor="middle" dominantBaseline="middle" className="fill-[#898781] text-[11px]">of {max}</text>
      </svg>
      <div className="mt-1 text-xs font-medium text-ink">{label}</div>
      {sub && <div className="text-[11px] text-ink-3">{sub}</div>}
    </div>
  );
}

/** Recharts tooltip in the house style. */
export function ChartTip({ active, payload, label, fmt, labelFmt }: {
  active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string | number;
  fmt?: (v: number) => string; labelFmt?: (l: string | number) => string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-hair bg-white px-3 py-2 text-xs shadow-lift">
      <div className="mb-1 font-medium text-ink">{labelFmt ? labelFmt(label ?? "") : label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center justify-between gap-4">
          <span className="inline-flex items-center gap-1.5 text-ink-2"><span className="h-2 w-2 rounded-full" style={{ background: p.color }} />{p.name}</span>
          <span className="num font-medium text-ink">{fmt ? fmt(p.value) : p.value}</span>
        </div>
      ))}
    </div>
  );
}
