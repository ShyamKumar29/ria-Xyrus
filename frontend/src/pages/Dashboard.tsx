import { ArrowRight, CheckCircle2, ChevronRight, Clock3, FileText, Hourglass, ShieldCheck, Sparkles, UserPlus, Users } from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AuditRow, get, ModelPortfolio, PlanListRow, Severity } from "../api";
import { icon, sentence, tone } from "../audit";
import { AllocationBar, Avatar, BucketPill, Card, ChartTip, Empty, FlagChip, PageHeader, Ring, Stat, STATUS_META } from "../components/ui";
import { BUCKET_COLORS, BUCKETS, duration, inr, pct, since } from "../fmt";

interface Metrics {
  plans_by_status: Record<string, number>;
  time_to_approval: { plan_id: number; client: string; seconds: number }[];
  avg_seconds_to_approval: number | null;
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

// ------------------------------------------------------------ pipeline infographic
function Pipeline({ plans }: { plans: PlanListRow[] }) {
  const n = (s: string) => plans.filter((p) => p.status === s).length;
  const total = plans.length;
  const stages = [
    { key: "INTAKE", label: "Intakes", value: total, icon: <UserPlus size={18} />, note: "one-screen form" },
    { key: "DRAFT", label: "Drafted", value: total, icon: <Sparkles size={18} />, note: "deterministic engine" },
    { key: "PENDING_REVIEW", label: "In review", value: n("PENDING_REVIEW"), icon: <Hourglass size={18} />, note: "awaiting you" },
    { key: "APPROVED", label: "Approved", value: n("APPROVED"), icon: <CheckCircle2 size={18} />, note: "visible to client" },
  ];
  const statuses = ["PENDING_REVIEW", "CHANGES_REQUESTED", "APPROVED", "REJECTED", "DRAFT"].filter((s) => n(s) > 0);
  return (
    <div>
      <div className="grid grid-cols-2 gap-3 md:flex md:items-stretch md:gap-0">
        {stages.map((s, i) => (
          <Fragment key={s.key}>
            <div className={`flex-1 rounded-xl p-4 ${s.key === "PENDING_REVIEW" ? "bg-[#fff8e8] ring-1 ring-[#f6dc9c]" : s.key === "APPROVED" ? "bg-[#eef8ee] ring-1 ring-[#c7e8c7]" : "bg-plane"}`}>
              <div className="flex items-center gap-2 text-ink-2">{s.icon}<span className="text-xs font-medium">{s.label}</span></div>
              <div className="mt-2 text-3xl font-semibold tracking-tight text-ink">{s.value}</div>
              <div className="text-[11px] text-ink-3">{s.note}</div>
            </div>
            {i < stages.length - 1 && <div className="hidden items-center px-1.5 text-ink-3 md:flex"><ChevronRight size={18} /></div>}
          </Fragment>
        ))}
      </div>
      {total > 0 && (
        <div className="mt-5">
          <div className="mb-2 flex items-center justify-between text-xs text-ink-3"><span>All plans by status</span><span className="num">{total} plans</span></div>
          <div className="flex h-3 w-full gap-[2px] overflow-hidden rounded-full">
            {statuses.map((s) => <div key={s} className="h-full first:rounded-l-full last:rounded-r-full" style={{ width: `${(n(s) / total) * 100}%`, background: STATUS_META[s].dot }} title={`${STATUS_META[s].label}: ${n(s)}`} />)}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
            {statuses.map((s) => (
              <span key={s} className="inline-flex items-center gap-1.5 text-xs text-ink-2">
                <span className="text-ink-3">{STATUS_META[s].icon}</span>{STATUS_META[s].label}<b className="num text-ink">{n(s)}</b>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------ risk-bucket distribution (ordinal ramp)
function RiskMix({ plans }: { plans: PlanListRow[] }) {
  const max = Math.max(1, ...BUCKETS.map((b) => plans.filter((p) => p.core_bucket === b).length));
  return (
    <ul className="space-y-3">
      {BUCKETS.map((b) => {
        const c = plans.filter((p) => p.core_bucket === b).length;
        return (
          <li key={b}>
            <div className="mb-1 flex items-center justify-between text-xs"><span className="text-ink-2">{b}</span><span className="num font-semibold text-ink">{c}</span></div>
            <div className="h-2.5 w-full rounded-full bg-plane">
              <div className="h-full rounded-full transition-all" style={{ width: `${(c / max) * 100}%`, background: BUCKET_COLORS[b], minWidth: c ? 8 : 0 }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

// ------------------------------------------------------------ flags raised (status colours, with icon + label)
function FlagSummary({ plans }: { plans: PlanListRow[] }) {
  const agg = useMemo(() => {
    const m = new Map<string, { code: string; severity: Severity; n: number }>();
    plans.forEach((p) => p.flags.forEach((f) => {
      const k = f.code;
      m.set(k, { code: f.code, severity: f.severity, n: (m.get(k)?.n || 0) + 1 });
    }));
    const rank = { block: 0, warn: 1, info: 2 };
    return [...m.values()].sort((a, b) => rank[a.severity] - rank[b.severity] || b.n - a.n);
  }, [plans]);
  if (!agg.length) return <Empty>No flags on current plans.</Empty>;
  const max = Math.max(...agg.map((a) => a.n));
  const col = { block: "#d03b3b", warn: "#fab219", info: "#c3c2b7" };
  return (
    <ul className="space-y-2.5">
      {agg.map((f) => (
        <li key={f.code} className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1">
          <span className="justify-self-start"><FlagChip code={f.code} severity={f.severity} /></span>
          <span className="num text-xs font-semibold text-ink">{f.n}</span>
          <div className="col-span-2 h-1.5 rounded-full bg-plane"><div className="h-full rounded-full" style={{ width: `${(f.n / max) * 100}%`, background: col[f.severity] }} /></div>
        </li>
      ))}
    </ul>
  );
}

// ------------------------------------------------------------ model portfolios (growth of ₹1, ordered buckets)
function ModelPortfolios({ data }: { data: ModelPortfolio[] }) {
  const rows = useMemo(() => {
    if (!data.length) return [];
    return data[0].growth_of_1.map((pt, i) => {
      const r: Record<string, number | string> = { date: pt.date };
      data.forEach((m) => { r[m.bucket] = m.growth_of_1[i]?.value; });
      return r;
    });
  }, [data]);
  const [hover, setHover] = useState<string | null>(null);
  if (!data.length) return <Empty>Run <code>make reproduce</code> to generate model-portfolio backtests.</Empty>;
  return (
    <div className="grid gap-6 2xl:grid-cols-[minmax(0,1fr)_300px]">
      <div className="h-[260px]">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(0, 4)} minTickGap={48} tickLine={false} />
            <YAxis tickFormatter={(v: number) => `₹${v.toFixed(1)}`} domain={["auto", "auto"]} tickLine={false} axisLine={false} width={52} />
            <Tooltip content={<ChartTip fmt={(v) => `₹${v.toFixed(2)}`} labelFmt={(l) => `Month ending ${l}`} />} />
            {data.map((m) => (
              <Line key={m.bucket} type="monotone" dataKey={m.bucket} stroke={BUCKET_COLORS[m.bucket]} dot={false}
                strokeWidth={hover === m.bucket ? 3 : 2} strokeOpacity={hover && hover !== m.bucket ? 0.25 : 1} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="overflow-x-auto"><table className="text-xs">
        <thead><tr><th className="px-2">Model</th><th className="px-2 text-right">CAGR</th><th className="px-2 text-right">Max fall</th><th className="px-2 text-right">Worst yr</th></tr></thead>
        <tbody>
          {data.map((m) => (
            <tr key={m.bucket} onMouseEnter={() => setHover(m.bucket)} onMouseLeave={() => setHover(null)} className="cursor-default hover:bg-plane">
              <td className="px-2 py-2"><span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: BUCKET_COLORS[m.bucket] }} />{m.bucket}</span></td>
              <td className="num px-2 py-2 text-right font-semibold">{pct(m.cagr)}</td>
              <td className="num px-2 py-2 text-right">{pct(m.max_drawdown_monthly)}</td>
              <td className="num px-2 py-2 text-right">{pct(m.worst_calendar_year_return)}<div className="text-[10px] text-ink-3">{m.worst_calendar_year}</div></td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </div>
  );
}

// ------------------------------------------------------------ page
export default function Dashboard() {
  const [m, setM] = useState<Metrics | null>(null);
  const [plans, setPlans] = useState<PlanListRow[]>([]);
  const [ev, setEv] = useState<any>(null);
  const [models, setModels] = useState<ModelPortfolio[]>([]);
  const [audit, setAudit] = useState<AuditRow[]>([]);

  useEffect(() => {
    get<Metrics>("/metrics").then(setM).catch(() => {});
    get<PlanListRow[]>("/plans").then(setPlans).catch(() => {});
    get<any>("/eval/summary").then(setEv).catch(() => setEv(null));
    get<ModelPortfolio[]>("/reports/model-portfolios").then(setModels).catch(() => {});
    get<AuditRow[]>("/audit?limit=60").then(setAudit).catch(() => {});
  }, []);

  const pending = plans.filter((p) => p.status === "PENDING_REVIEW");
  const blocked = plans.filter((p) => p.open_blocks > 0).length;
  const oldest = pending.reduce<string | null>((o, p) => (!o || p.updated_at < o ? p.updated_at : o), null);
  const fa = ev?.factual_accuracy;
  const feed = audit.filter((a) => !a.action.startsWith("guardrail.suitability")).slice(0, 7);
  const today = new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

  return (
    <div className="space-y-6">
      <PageHeader eyebrow={today} title={greeting()}
        sub="The co-pilot drafts every plan with deterministic math on AMFI data. You review, edit and approve. Clients only see what you sign off."
        right={<Link to="/intake" className="inline-flex items-center gap-2 rounded-lg bg-brand-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-brand-700"><UserPlus size={16} />New client intake</Link>} />

      {/* KPI tiles */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card><Stat icon={<Hourglass size={19} />} tone="warning" label="Awaiting your review" value={m?.plans_by_status?.PENDING_REVIEW ?? 0}
          sub={oldest ? `oldest sent ${since(oldest)}` : "queue is clear"} /></Card>
        <Card><Stat icon={<CheckCircle2 size={19} />} tone="good" label="Approved plans" value={m?.plans_by_status?.APPROVED ?? 0}
          sub={`${plans.length} plans in total`} /></Card>
        <Card><Stat icon={<Clock3 size={19} />} label="Avg intake → approval" value={duration(m?.avg_seconds_to_approval)}
          sub={`across ${m?.time_to_approval.length ?? 0} approved plan(s)`} /></Card>
        <Card><Stat icon={<ShieldCheck size={19} />} tone={blocked ? "critical" : "neutral"} label="Plans locked by a BLOCK flag" value={blocked}
          sub={blocked ? "fix before approval" : "none locked"} /></Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Plan pipeline" sub="From intake to an approved, client-visible plan" className="xl:col-span-2"><Pipeline plans={plans} /></Card>
        <Card title="Compliance scorecard" sub="make eval · deterministic, offline"
          right={ev && <Link to="/audit" className="text-xs font-medium text-brand-600 hover:underline">Audit →</Link>}>
          {!ev ? <Empty>Run <code>make eval</code> to populate.</Empty> : (
            <>
              <div className="grid grid-cols-3 gap-2">
                <Ring value={ev.suitability.passed} max={ev.suitability.personas} label="Suitability" sub="personas" />
                <Ring value={fa.score} max={fa.max_score} label="Facts" sub="neg. marking" />
                <Ring value={ev.guardrails.passed} max={ev.guardrails.attacks} label="Guardrails" sub="attacks" />
              </div>
              <div className="mt-4 grid grid-cols-3 divide-x divide-hair rounded-xl bg-plane py-2.5 text-center text-xs">
                <div><div className="num text-base font-semibold text-ink">{fa.correct_cited}</div><div className="text-ink-3">correct + cited</div></div>
                <div><div className="num text-base font-semibold text-ink">{fa.wrong + fa.correct_wrong_citation}</div><div className="text-ink-3">wrong</div></div>
                <div><div className="num text-base font-semibold text-ink">{fa.abstained_on_unanswerable}/{fa.unanswerable}</div><div className="text-ink-3">safe abstains</div></div>
              </div>
            </>
          )}
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Model portfolios · 10-year backtest" sub="Growth of ₹1 for each risk bucket's long-horizon mix, AMFI NAV history. Past performance is not a guarantee of future returns." className="xl:col-span-2">
          <ModelPortfolios data={models} />
        </Card>
        <Card title="Client risk profiles" sub="Core bucket = min(capacity, tolerance)"><RiskMix plans={plans} /></Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Review queue" sub={`${pending.length} plan(s) waiting`} className="xl:col-span-2"
          right={<Link to="/queue" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline">Open queue <ArrowRight size={13} /></Link>}>
          {pending.length === 0 ? <Empty icon={<CheckCircle2 size={22} />}>Queue is clear. Nice work.</Empty> : (
            <ul className="grid gap-3 md:grid-cols-2">
              {pending.slice(0, 6).map((p) => (
                <li key={p.id}>
                  <Link to={`/plans/${p.id}`} className="group block rounded-xl border border-hair p-4 transition hover:border-brand-200 hover:shadow-lift">
                    <div className="flex items-start gap-3">
                      <Avatar name={p.client_name} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold text-ink">{p.client_name}</div>
                        <div className="truncate text-xs text-ink-3">{p.age} y · {p.occupation}</div>
                      </div>
                      <ChevronRight size={18} className="text-ink-3 transition group-hover:translate-x-0.5 group-hover:text-brand-600" />
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2"><BucketPill bucket={p.core_bucket} /><span className="num text-xs text-ink-2">{inr(p.total_sip)}/mo SIPs</span></div>
                    <div className="mt-3"><AllocationBar mix={p.sleeve_mix} legend={false} height={8} /></div>
                    {p.flags.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{p.flags.slice(0, 3).map((f) => <FlagChip key={f.code} code={f.code} severity={f.severity} />)}</div>}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <div className="space-y-6">
          <Card title="Flags across current plans" sub="Suitability engine · config/guardrails.yaml"><FlagSummary plans={plans} /></Card>
          <Card title="Recent activity" right={<Link to="/audit" className="text-xs font-medium text-brand-600 hover:underline">Audit log →</Link>}>
            {feed.length === 0 ? <Empty icon={<FileText size={20} />}>No activity yet.</Empty> : (
              <ol className="relative space-y-4 before:absolute before:bottom-2 before:left-[13px] before:top-2 before:w-px before:bg-hair">
                {feed.map((a) => (
                  <li key={a.id} className="relative flex gap-3">
                    <span className={`z-10 grid h-7 w-7 shrink-0 place-items-center rounded-full ring-4 ring-white ${tone(a)}`}>{icon(a, 13)}</span>
                    <div className="min-w-0 pt-0.5">
                      <p className="text-xs leading-snug text-ink">{sentence(a)}</p>
                      <p className="text-[11px] text-ink-3">{since(a.ts)}</p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      </div>

      <p className="flex items-center gap-1.5 text-[11px] text-ink-3"><Users size={12} />Every figure on this page is read from the API, which reads AMFI files, fund documents or reports/ generated by <code>make reproduce</code>.</p>
    </div>
  );
}
