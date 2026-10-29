import { Ban, CheckCircle2, ChevronDown, Download, Eye, FilePlus2, Fingerprint, MessageSquareText, PencilLine, ScrollText, Search, ShieldAlert, UserPlus, X } from "lucide-react";
import { ReactNode, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AuditRow, get } from "../api";
import { actorName, Category, CATEGORIES, category, icon, planLink, sentence, tone } from "../audit";
import { Avatar, Button, Card, Empty, PageHeader, Stat } from "../components/ui";
import { parseTs } from "../fmt";

const PAGE = 100;
const CAT_ICON: Record<Category, ReactNode> = {
  intake: <UserPlus size={15} />, draft: <FilePlus2 size={15} />, decision: <CheckCircle2 size={15} />, edit: <PencilLine size={15} />,
  guardrail: <ShieldAlert size={15} />, refused: <Ban size={15} />, research: <MessageSquareText size={15} />, client: <Eye size={15} />,
};

const dayKey = (s: string) => new Date(parseTs(s) as number).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const timeOf = (s: string) => new Date(parseTs(s) as number).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
const secsOf = (s: string) => new Date(parseTs(s) as number).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function isBlock(a: AuditRow): boolean {
  const d = a.details || {};
  return a.action === "guardrail.input_block" || (a.action === "guardrail.client_request" && !!d.blocked) || (a.action === "guardrail.suitability_flag" && d.severity === "block");
}

function Value({ v }: { v: unknown }) {
  if (v === null || v === undefined || v === "") return <span className="text-ink-3">—</span>;
  if (typeof v === "boolean") return <span>{v ? "yes" : "no"}</span>;
  if (typeof v === "string" || typeof v === "number") return <span className="break-words">{String(v)}</span>;
  if (Array.isArray(v) && v.every((x) => typeof x !== "object")) return <span>{v.join(", ") || "—"}</span>;
  return <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-plane p-2 text-[11px] text-ink-2">{JSON.stringify(v, null, 2)}</pre>;
}

function Event({ a }: { a: AuditRow }) {
  const [open, setOpen] = useState(false);
  const cat = category(a);
  const link = planLink(a);
  const entries = Object.entries(a.details || {}).filter(([k]) => k !== "sebi");
  return (
    <li className={open ? "bg-surface" : ""}>
      <div role="button" tabIndex={0} onClick={() => setOpen(!open)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setOpen(!open))}
        className="grid cursor-pointer grid-cols-[52px_36px_minmax(0,1fr)_auto] items-start gap-x-3 px-4 py-3.5 transition hover:bg-plane/70 sm:grid-cols-[64px_36px_minmax(0,1fr)_auto] sm:gap-x-4 sm:px-5">
        <span className="num pt-2 text-xs text-ink-3" title={secsOf(a.ts)}>{timeOf(a.ts)}</span>
        <span className={`grid h-9 w-9 place-items-center rounded-xl ${tone(a)}`}>{icon(a, 16)}</span>
        <div className="min-w-0 pt-0.5">
          <p className="text-sm leading-snug text-ink">{sentence(a)}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] text-ink-3">
            <span className="rounded-md bg-plane px-1.5 py-0.5 font-medium text-ink-2 ring-1 ring-hair">{CATEGORIES[cat].label}</span>
            <span>{actorName(a.actor)}</span>
            <span className="text-hair">•</span>
            <code>{a.action}</code>
            {a.inputs_hash && <span className="hidden items-center gap-1 md:inline-flex" title="SHA-256 of the inputs (first 16 hex)"><Fingerprint size={11} /><code>{a.inputs_hash}</code></span>}
          </div>
        </div>
        <div className="flex items-center gap-3 pt-1.5">
          {link && <Link to={link} onClick={(e) => e.stopPropagation()} className="whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-medium text-brand-700 ring-1 ring-brand-200 hover:bg-brand-50">Plan #{a.entity_id}</Link>}
          <ChevronDown size={16} className={`shrink-0 text-ink-3 transition ${open ? "rotate-180" : ""}`} />
        </div>
      </div>
      {open && (
        <div className="pb-4 pl-[120px] pr-5 sm:pl-[140px]">
          <div className="rounded-xl border border-hair bg-white p-4">
            {entries.length === 0 ? <p className="text-xs text-ink-3">No additional details.</p> : (
              <dl className="grid gap-x-6 gap-y-2 text-xs sm:grid-cols-[150px_minmax(0,1fr)]">
                {entries.map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="font-medium capitalize text-ink-3">{k.replace(/_/g, " ")}</dt>
                    <dd className="text-ink"><Value v={v} /></dd>
                  </div>
                ))}
              </dl>
            )}
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t border-hair pt-3 text-[11px] text-ink-3">
              <span>Event #{a.id}</span><span>{a.entity} {a.entity_id}</span><span className="num">{a.ts}</span>
              {a.inputs_hash && <span className="inline-flex items-center gap-1"><Fingerprint size={11} /><code>{a.inputs_hash}</code></span>}
            </div>
          </div>
        </div>
      )}
    </li>
  );
}

function toCsv(rows: AuditRow[]): string {
  const esc = (s: unknown) => `"${String(s ?? "").replace(/"/g, '""')}"`;
  const head = ["id", "ts", "actor", "action", "entity", "entity_id", "inputs_hash", "summary", "details"];
  return [head.join(","), ...rows.map((r) => [r.id, r.ts, r.actor, r.action, r.entity, r.entity_id, r.inputs_hash, sentence(r), JSON.stringify(r.details)].map(esc).join(","))].join("\n");
}

function RailButton({ on, onClick, children, count }: { on: boolean; onClick: () => void; children: ReactNode; count?: number }) {
  return (
    <button onClick={onClick}
      className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition ${on ? "bg-brand-50 font-medium text-brand-800 ring-1 ring-brand-200" : "text-ink-2 hover:bg-plane"}`}>
      {children}
      {count !== undefined && <span className={`num ml-auto rounded-full px-2 text-[11px] ${on ? "bg-white text-brand-700" : "bg-plane text-ink-2"}`}>{count}</span>}
    </button>
  );
}

export default function Audit() {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [cats, setCats] = useState<Set<Category>>(new Set());
  const [q, setQ] = useState("");
  const [actor, setActor] = useState("");
  const [plan, setPlan] = useState("");
  const [hideFlags, setHideFlags] = useState(false);
  const [limit, setLimit] = useState(PAGE);

  useEffect(() => { get<AuditRow[]>("/audit?limit=1000").then(setRows).catch(() => setRows([])); }, []);

  const all = rows || [];
  const actors = useMemo(() => {
    const c: Record<string, number> = {};
    all.forEach((r) => { c[r.actor] = (c[r.actor] || 0) + 1; });
    return Object.entries(c).sort((a, b) => b[1] - a[1]);
  }, [rows]);
  const counts = useMemo(() => {
    const c: Partial<Record<Category, number>> = {};
    all.forEach((r) => { const k = category(r); c[k] = (c[k] || 0) + 1; });
    return c;
  }, [rows]);
  const filtered = useMemo(() => all.filter((r) =>
    (cats.size === 0 || cats.has(category(r)))
    && (!actor || r.actor === actor)
    && (!plan || (r.entity === "plan" && r.entity_id === plan))
    && (!hideFlags || r.action !== "guardrail.suitability_flag")
    && (!q || `${sentence(r)} ${r.action} ${r.actor} ${JSON.stringify(r.details)}`.toLowerCase().includes(q.toLowerCase()))), [rows, cats, actor, plan, q, hideFlags]);
  const groups = useMemo(() => {
    const g: { day: string; items: AuditRow[] }[] = [];
    filtered.slice(0, limit).forEach((r) => {
      const d = dayKey(r.ts);
      if (!g.length || g[g.length - 1].day !== d) g.push({ day: d, items: [] });
      g[g.length - 1].items.push(r);
    });
    return g;
  }, [filtered, limit]);

  useEffect(() => { setLimit(PAGE); }, [cats, actor, plan, q, hideFlags]);

  const toggle = (c: Category) => setCats((s) => { const n = new Set(s); n.has(c) ? n.delete(c) : n.add(c); return n; });
  const active = cats.size > 0 || !!q || !!actor || !!plan || hideFlags;
  const clear = () => { setCats(new Set()); setQ(""); setActor(""); setPlan(""); setHideFlags(false); };

  const approvals = all.filter((r) => r.action === "plan.approve").length;
  const guard = all.filter((r) => category(r) === "guardrail");
  const blocks = guard.filter(isBlock).length;
  const refused = counts.refused || 0;
  const views = counts.client || 0;

  function download() {
    const blob = new Blob([toCsv(filtered)], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const el = document.createElement("a");
    el.href = url; el.download = `audit-log-${new Date().toISOString().slice(0, 10)}.csv`; el.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div>
      <PageHeader eyebrow="Compliance" title="Audit log"
        sub="An append-only record of every intake, draft, guardrail hit, edit, approval and client view, each with the hash of its inputs."
        right={<Button kind="secondary" onClick={download} disabled={!filtered.length}><Download size={15} />Export CSV</Button>} />

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat label="Plans approved" value={approvals} sub="signed by a named adviser" icon={<CheckCircle2 size={18} />} tone="good" /></Card>
        <Card><Stat label="Guardrail checks" value={guard.length} sub={`${blocks} blocked outright`} icon={<ShieldAlert size={18} />} tone={blocks ? "critical" : "neutral"} /></Card>
        <Card><Stat label="Refused actions" value={refused} sub="stopped by the server" icon={<Ban size={18} />} tone="neutral" /></Card>
        <Card><Stat label="Client views" value={views} sub="approved versions only" icon={<Eye size={18} />} tone="brand" /></Card>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        <aside className="space-y-4 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
          <Card pad={false}>
            <div className="space-y-5 p-4">
              <div className="relative">
                <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" />
                <input className="w-full pl-9" placeholder="Search events…" value={q} onChange={(e) => setQ(e.target.value)} />
              </div>

              <div>
                <div className="eyebrow mb-2 px-1">Event type</div>
                <div className="space-y-0.5">
                  {(Object.keys(CATEGORIES) as Category[]).filter((c) => counts[c]).map((c) => (
                    <RailButton key={c} on={cats.has(c)} onClick={() => toggle(c)} count={counts[c]}>
                      <span className={cats.has(c) ? "text-brand-600" : "text-ink-3"}>{CAT_ICON[c]}</span>{CATEGORIES[c].label}
                    </RailButton>
                  ))}
                </div>
              </div>

              <div>
                <div className="eyebrow mb-2 px-1">Who</div>
                <div className="space-y-0.5">
                  {actors.map(([x, n]) => (
                    <RailButton key={x} on={actor === x} onClick={() => setActor(actor === x ? "" : x)} count={n}>
                      <Avatar name={actorName(x)} size={22} />{actorName(x)}
                    </RailButton>
                  ))}
                </div>
              </div>

              <div className="space-y-3">
                <div>
                  <div className="eyebrow mb-2 px-1">Plan</div>
                  <input className="w-full" inputMode="numeric" placeholder="Plan number, e.g. 6" value={plan} onChange={(e) => setPlan(e.target.value.replace(/\D/g, ""))} />
                </div>
                <label className="flex cursor-pointer items-center gap-2 px-1 font-normal text-ink-2">
                  <input type="checkbox" checked={hideFlags} onChange={(e) => setHideFlags(e.target.checked)} />Hide per-plan flag entries
                </label>
              </div>
            </div>
            {active && (
              <div className="border-t border-hair px-4 py-3">
                <button onClick={clear} className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-2 hover:text-ink"><X size={13} />Clear all filters</button>
              </div>
            )}
          </Card>
        </aside>

        <div className="space-y-6">
          <div className="flex items-center justify-between px-1 text-xs text-ink-3">
            <span><b className="num font-semibold text-ink">{filtered.length}</b> of {all.length} events{active ? " match your filters" : ""}</span>
            <span className="hidden sm:inline">Click an event for its full record</span>
          </div>
          {rows === null ? <Card><p className="text-sm text-ink-3">Loading…</p></Card>
            : groups.length === 0 ? <Empty icon={<ScrollText size={24} />}>No events match these filters.</Empty>
            : groups.map((g) => (
              <Card key={g.day} pad={false}>
                <div className="flex items-center justify-between gap-3 border-b border-hair px-5 py-3">
                  <h2 className="text-sm font-semibold text-ink">{g.day}</h2>
                  <span className="num text-xs text-ink-3">{g.items.length} event{g.items.length !== 1 ? "s" : ""}</span>
                </div>
                <ol className="divide-y divide-hair/70">{g.items.map((a) => <Event key={a.id} a={a} />)}</ol>
              </Card>
            ))}
          {filtered.length > limit && (
            <div className="text-center"><Button kind="secondary" onClick={() => setLimit(limit + PAGE)}>Show {Math.min(PAGE, filtered.length - limit)} more</Button></div>
          )}
        </div>
      </div>
    </div>
  );
}
