// Display formatting only. Every value formatted here comes from the backend; nothing is computed for display.

export function inr(x: number | null | undefined, opts: { compact?: boolean } = {}): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  const n = Math.round(x);
  if (opts.compact) {
    const a = Math.abs(n);
    if (a >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
    if (a >= 1e5) return `₹${(n / 1e5).toFixed(2)} L`;
  }
  return "₹" + n.toLocaleString("en-IN");
}

export const pct = (x: number | null | undefined, d = 1) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : `${(x * 100).toFixed(d)}%`;

export const dt = (s: string | null | undefined) => (s ? new Date(parseTs(s) as number).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—");

export function duration(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return "—";
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  if (h >= 24) return `${Math.floor(h / 24)}d ${h % 24}h`;
  if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
  return m ? `${m}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`;
}

// Categorical slots in FIXED order (validated: scripts/validate_palette.js, light surface #fcfcfb).
// Identity follows the sleeve, never its rank. Slots 3-5 sit below 3:1, so every use carries a visible label/legend.
export const SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];
export const SLEEVE_ORDER = ["equity_large_index", "equity_flexi", "equity_mid", "equity_small", "hybrid_conservative", "debt_core", "liquid"];
export const SLEEVE_COLORS: Record<string, string> = Object.fromEntries(SLEEVE_ORDER.map((s, i) => [s, SERIES[i]]));
export const SLEEVE_SHORT: Record<string, string> = {
  equity_large_index: "Nifty 50 index", equity_flexi: "Flexi cap", equity_mid: "Mid cap", equity_small: "Small cap",
  hybrid_conservative: "Conservative hybrid", debt_core: "High-quality debt", liquid: "Liquid",
};
// Asset classes (3 series: first three slots, validated all-pairs)
export const ASSET_COLORS = { Equity: SERIES[0], Debt: SERIES[1], Liquid: SERIES[2] };
// Risk buckets are ORDERED -> one-hue ordinal ramp (validated --ordinal), light = conservative.
export const BUCKETS = ["Conservative", "Moderately Conservative", "Moderate", "Moderately Aggressive", "Aggressive"];
export const BUCKET_COLORS: Record<string, string> = Object.fromEntries(
  BUCKETS.map((b, i) => [b, ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"][i]]),
);
export const STATUS_HEX = { good: "#0ca30c", warning: "#fab219", serious: "#ec835a", critical: "#d03b3b" };

export function since(s: string | null | undefined, now = Date.now()): string {
  const t = parseTs(s);
  if (t === null) return "—";
  const m = Math.max(0, Math.round((now - t) / 60000));
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} h ago`;
  return `${Math.floor(h / 24)} d ago`;
}

export function initials(name: string): string {
  const w = name.replace(/\(.*?\)/g, "").replace(/^(mr|mrs|ms|dr)\.?\s+/i, "").split(/[\s&]+/).filter(Boolean);
  return (w[0]?.[0] || "?").toUpperCase() + (w.length > 1 ? w[w.length - 1][0].toUpperCase() : "");
}


// SQLite returns naive UTC timestamps; treat a timestamp without an offset as UTC.
export function parseTs(s: string | null | undefined): number | null {
  if (!s) return null;
  return Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s + "Z");
}

export function yrs(y: number | null | undefined): string {
  if (y === null || y === undefined) return "—";
  if (y < 1) return `${Math.max(1, Math.round(y * 12))} mo`;
  return `${Number.isInteger(y) ? y : y.toFixed(1)} y`;
}
