import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { get, PlanRow, post } from "../api";
import { AllocationBar, Avatar, BucketPill, Button, Card, ChartTip, Empty, ErrorNote, FlagItem, Stat, StatusBadge } from "../components/ui";
import { ArrowLeft, Eye, Lock, PiggyBank, Repeat, ShieldAlert, TrendingUp, Wallet } from "lucide-react";
import { ASSET_COLORS, dt, duration, inr, parseTs, pct, SERIES, SLEEVE_COLORS, yrs } from "../fmt";

type Shortlist = Record<string, { scheme_code: number; scheme_name: string; ter_direct_pct: number; aum_cr: number }[]> & { considered?: unknown };

function useAdviserName(): [string, (s: string) => void] {
  const [n, setN] = useState(() => {
    try { return localStorage.getItem("adviser_name") || ""; } catch { return ""; }
  });
  return [n, (s) => { setN(s); try { localStorage.setItem("adviser_name", s); } catch { /* ignore */ } }];
}

function mixOf(lines: { sleeve: string; sip_monthly: number; lumpsum: number }[]): Record<string, number> {
  const m: Record<string, number> = {};
  lines.forEach((l) => { m[l.sleeve] = (m[l.sleeve] || 0) + l.sip_monthly * 12 + l.lumpsum; });
  const t = Object.values(m).reduce((a, b) => a + b, 0) || 1;
  return Object.fromEntries(Object.entries(m).map(([k, v]) => [k, v / t]));
}

export default function PlanReview() {
  const { id } = useParams();
  const [p, setP] = useState<PlanRow | null>(null);
  const [sl, setSl] = useState<Shortlist | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [adviser, setAdviser] = useAdviserName();
  const [ack, setAck] = useState(false);
  const [comment, setComment] = useState("");
  const [overrides, setOverrides] = useState<Record<string, number>>({});
  const [note, setNote] = useState("");
  const [goalIdx, setGoalIdx] = useState(0);
  const [now, setNow] = useState(Date.now());

  const load = () => get<PlanRow>(`/plans/${id}`).then((r) => { setP(r); setOverrides(r.plan.meta?.overrides || {}); }).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    get<Shortlist>("/funds/shortlist").then(setSl).catch(() => {});
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [id]);

  const plan = p?.plan;
  const goals = plan?.goals || [];
  const g = goals[Math.min(goalIdx, Math.max(0, goals.length - 1))];
  const sleevesUsed = useMemo(() => Array.from(new Set((plan?.portfolio || []).map((l) => l.sleeve))), [plan]);
  const needsAck = (plan?.suitability_flags || []).filter((f) => f.severity !== "info");

  async function act(action: "approve" | "request-changes" | "reject") {
    setBusy(true); setErr(null);
    try {
      const r = await post<PlanRow>(`/plans/${id}/${action}`, { actor: adviser, comment, acknowledge_flags: ack });
      setP(r); setComment(""); setAck(false);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  async function saveEdit() {
    setBusy(true); setErr(null);
    try {
      const changed = Object.fromEntries(Object.entries(overrides).filter(([s, c]) => c && c !== (plan?.meta?.overrides || {})[s]));
      const r = await post<PlanRow>(`/plans/${id}/edit`, { actor: adviser || "adviser", fund_overrides: changed, note: note || undefined });
      setP(r); setNote("");
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  if (err && !p) return <ErrorNote error={err} />;
  if (!p || !plan) return <p className="text-sm text-ink-3">Loading…</p>;

  const start = parseTs(p.intake_started_at);
  const end = p.status === "APPROVED" ? parseTs(p.approved_at) : now;
  const elapsed = start && end ? (end - start) / 1000 : null;
  const cf = plan.cashflow;
  const bt = plan.backtest;

  return (
    <div className="space-y-4">
      <Link to="/queue" className="inline-flex items-center gap-1 text-xs font-medium text-ink-3 hover:text-ink"><ArrowLeft size={13} />Approval queue</Link>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-hair bg-white p-5 shadow-card">
        <div className="flex min-w-0 items-center gap-4">
          <Avatar name={p.client_name} size={56} />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-[22px] font-semibold tracking-tight text-ink">{p.client_name}</h1>
              <StatusBadge status={p.status} /><BucketPill bucket={plan.profile.core_bucket} />
            </div>
            <p className="mt-1 text-sm text-ink-3">{plan.client.age} years · {plan.client.occupation} · {plan.client.city} · plan #{p.id} v{p.current_version}
              {p.approved_version ? ` · approved v${p.approved_version} by ${p.approved_by}` : ""}</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className={`rounded-xl px-4 py-2 text-right ${p.status === "APPROVED" ? "bg-[#e7f6e7] text-[#006300]" : "bg-ink text-white"}`} title="Intake start → adviser approval">
            <div className="text-[10px] font-medium uppercase tracking-wider opacity-70">{p.status === "APPROVED" ? "Intake → approval" : "Since intake"}</div>
            <div className="num font-mono text-lg font-semibold leading-tight">{duration(elapsed)}</div>
          </div>
          <Link to={`/client/${p.client_id}`} className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-ink ring-1 ring-hair hover:bg-plane"><Eye size={15} />Client view</Link>
        </div>
      </div>

      {p.open_blocks.length > 0 && (
        <div className="flex items-center gap-2 rounded-xl border border-[#f2c4c4] bg-[#fbe9e9] px-4 py-3 text-sm text-[#a42a2a]">
          <Lock size={16} /><b>Approval is locked.</b> Open BLOCK flag(s): {p.open_blocks.map((b) => b.code).join(", ")}. Edit the plan to resolve them.
        </div>
      )}
      <ErrorNote error={err} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
        <Card className="lg:col-span-2"><Stat icon={<ShieldAlert size={18} />} label="Risk profile" value={<span className="text-base">{plan.profile.core_bucket}</span>} sub={`capacity ${plan.profile.core_capacity} · tolerance ${plan.profile.tolerance.score}`} /></Card>
        <Card className="lg:col-span-2"><Stat icon={<Wallet size={18} />} tone="neutral" label="Monthly surplus" value={inr(cf.monthly_surplus)} sub={`income ${inr(cf.monthly_income)} − exp ${inr(cf.monthly_expenses)} − EMI ${inr(cf.monthly_emi)}`} /></Card>
        <Card className="lg:col-span-2"><Stat icon={<PiggyBank size={18} />} tone={cf.sip_exceeds_surplus ? "critical" : "good"} label="Goal SIPs (flat)" value={inr(cf.total_goal_sip)} sub={cf.sip_exceeds_surplus ? "exceeds surplus" : "within surplus"} /></Card>
        <Card className="lg:col-span-3"><Stat icon={<TrendingUp size={18} />} tone={cf.sip_stepup_exceeds_surplus ? "critical" : "good"} label="With 10% step-up (yr 1)" value={inr(cf.total_goal_sip_stepup_initial)} sub={cf.sip_stepup_exceeds_surplus ? "exceeds surplus" : "within surplus"} /></Card>
        <Card className="lg:col-span-3"><Stat icon={<Repeat size={18} />} tone="neutral" label="Emergency build" value={cf.emergency_build_months ? `${inr(cf.emergency_build_monthly)} × ${cf.emergency_build_months} mo` : "—"}
          sub={cf.idle_cash_redeployed ? `Idle ${inr(cf.idle_cash_redeployed.excess_amount, { compact: true })} moved by STP` : "liquid fund first"} /></Card>
      </div>

      <div className="grid gap-4 2xl:grid-cols-3">
        <Card title="Goals" className="2xl:col-span-2">
          <div className="overflow-x-auto"><table>
            <thead><tr className="[&>th]:whitespace-nowrap"><th>Goal</th><th>Years</th><th>Bucket</th><th title="Target in future rupees (inflated)">Target</th><th title="Flat monthly SIP">SIP / mo</th><th title="Year-1 SIP with 10% annual step-up">Step-up SIP</th><th title="Flat SIP if returns are 2 percentage points lower">SIP at −2pp</th><th title="Equity share today on the glide path">Equity</th></tr></thead>
            <tbody>
              {goals.map((x, i) => (
                <tr key={x.goal} onClick={() => setGoalIdx(i)} className={`cursor-pointer [&>td.tabular-nums]:whitespace-nowrap ${i === goalIdx ? "bg-brand-50" : "hover:bg-plane"}`}>
                  <td className="min-w-[220px] font-medium">{x.goal}{x.adviser_edited && <span className="ml-1 text-[11px] text-violet-700">edited</span>}
                    {x.note && <div className="text-[11px] font-normal text-ink-3">{x.note}</div>}</td>
                  <td className="tabular-nums">{yrs(x.years)}</td>
                  <td>{x.bucket}</td>
                  <td className="tabular-nums">{x.decumulation ? `corpus ${inr(x.corpus, { compact: true })}` : inr(x.target_future, { compact: true })}</td>
                  <td className="tabular-nums">{inr(x.sip_monthly)}</td>
                  <td className="tabular-nums">{inr(x.sip_stepup_initial)}</td>
                  <td className="tabular-nums">{inr(x.sip_monthly_stress)}</td>
                  <td className="tabular-nums">{pct(x.equity_now, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </Card>

        <Card title={`Glide path · ${g?.goal ?? ""}`}>
          {g && g.glide_path.length > 1 ? (<>
            <ResponsiveContainer width="100%" height={220}>
              <AreaChart data={g.glide_path.map((r) => ({ year: r.year, Equity: +(r.equity * 100).toFixed(1), Debt: +(r.debt * 100).toFixed(1), Liquid: +(r.liquid * 100).toFixed(1) }))}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="year" tickLine={false} tickFormatter={(y: number) => `+${y}y`} />
                <YAxis unit="%" domain={[0, 100]} tickLine={false} axisLine={false} width={44} />
                <Tooltip content={<ChartTip fmt={(v) => `${v}%`} labelFmt={(l) => `Year +${l}`} />} />
                {(["Equity", "Debt", "Liquid"] as const).map((k) => (
                  <Area key={k} type="stepAfter" dataKey={k} stackId="1" stroke="#fcfcfb" strokeWidth={2} fill={ASSET_COLORS[k]} fillOpacity={0.9} isAnimationActive={false} />
                ))}
              </AreaChart>
            </ResponsiveContainer>
            <div className="mt-2 flex justify-center gap-4 text-[11px] text-ink-2">
              {(["Equity", "Debt", "Liquid"] as const).map((k) => <span key={k} className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: ASSET_COLORS[k] }} />{k}</span>)}
            </div>
          </>) : <Empty>{g?.decumulation ? "Income goal: 3-bucket structure below." : "Held fully in a liquid fund."}</Empty>}
        </Card>
      </div>

      {goals.filter((x) => x.decumulation).map((x) => {
        const d = x.decumulation!;
        return (
          <Card key={x.goal} title={`Retirement income · ${x.goal}`}>
            <div className="grid gap-4 md:grid-cols-4">
              <Stat label="Initial withdrawal" value={`${inr(d.initial_monthly_withdrawal)}/mo`} sub={`${pct(d.initial_annual_withdrawal_rate)} of corpus a year`} />
              <Stat label="Corpus lasts (base)" value={d.base.survives ? `full ${x.years} y` : `${d.base.lasts_years} y`} />
              <Stat label="Corpus lasts (−2pp stress)" value={d.stress.survives ? `full ${x.years} y` : `${d.stress.lasts_years} y`} />
              <Stat label="Sustainable spend (today's ₹)" value={`${inr(d.sustainable_monthly_expense_today)}/mo`} sub="pension included" />
            </div>
            <div className="mt-3 grid gap-2 md:grid-cols-3">
              {Object.entries(d.buckets).filter(([, v]) => typeof v === "object").map(([k, v]: [string, any]) => (
                <div key={k} className="rounded-lg bg-plane p-2 text-sm"><b>{k.replace("_", " ")}</b>: {inr(v.amount, { compact: true })}<div className="text-xs text-ink-3">{v.purpose}</div></div>
              ))}
            </div>
            {typeof d.buckets.refill_rule === "string" && <p className="mt-2 text-xs text-ink-2">{d.buckets.refill_rule as string}</p>}
            <p className="mt-1 text-xs text-ink-3">{d.summary}</p>
          </Card>
        );
      })}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Funds" sub="Direct plans only · TER and AUM from AMFI files" className="lg:col-span-2">
          <div className="mb-4 rounded-xl bg-plane p-3"><div className="mb-2 text-[11px] font-medium text-ink-3">Fund mix by money (SIPs × 12 + lump sums)</div><AllocationBar mix={mixOf(plan.portfolio)} /></div>
          <div className="overflow-x-auto"><table>
            <thead><tr><th>Fund</th><th>Sleeve</th><th>SIP / mo</th><th>Lump sum</th><th>TER (Direct)</th></tr></thead>
            <tbody>
              {plan.fund_totals.map((t) => {
                const line = plan.portfolio.find((l) => l.scheme_code === t.scheme_code);
                return (
                  <tr key={t.scheme_code}>
                    <td className="font-medium">{t.scheme_name}
                      <div className="text-[11px] font-normal text-ink-3">{line?.plan} · Growth · AMFI {t.scheme_code}{line?.has_documents ? " · docs in library" : ""}{line?.off_shortlist ? " · off-shortlist (adviser pick)" : ""}</div></td>
                    <td><span className="mr-1 inline-block h-2 w-2 rounded-full" style={{ background: SLEEVE_COLORS[t.sleeve] }} />{line?.sleeve_label}</td>
                    <td className="tabular-nums">{inr(t.sip_monthly)}</td>
                    <td className="tabular-nums">{inr(t.lumpsum)}</td>
                    <td className="tabular-nums">{t.ter_direct_pct != null ? `${t.ter_direct_pct.toFixed(2)}%` : "not in AMFI TER file"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table></div>
          {sl && p.status !== "REJECTED" && (
            <div className="mt-4 rounded-lg border border-hair p-3">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-3">Adviser edit → new version</div>
              <div className="grid gap-2 md:grid-cols-2">
                {sleevesUsed.map((s) => (
                  <div key={s} className="flex flex-col gap-1">
                    <label>{plan.portfolio.find((l) => l.sleeve === s)?.sleeve_label}</label>
                    <select value={overrides[s] ?? (sl[s]?.[0]?.scheme_code || "")} onChange={(e) => setOverrides({ ...overrides, [s]: Number(e.target.value) })}>
                      {(sl[s] || []).map((o) => <option key={o.scheme_code} value={o.scheme_code}>{o.scheme_name} · TER {o.ter_direct_pct?.toFixed(2)}% · AUM ₹{Math.round(o.aum_cr).toLocaleString("en-IN")} Cr</option>)}
                    </select>
                  </div>
                ))}
              </div>
              <textarea className="mt-2 w-full" rows={2} placeholder="Adviser note (appended to the client narrative)" value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="mt-2 flex items-center gap-2">
                <Button kind="secondary" onClick={saveEdit} disabled={busy}>Save as v{p.current_version + 1}</Button>
                <span className="text-xs text-ink-3">Editing an approved plan sends it back to review and hides it from the client.</span>
              </div>
            </div>
          )}
        </Card>

        <Card title={`Suitability flags (${plan.suitability_flags.length})`}>
          {plan.suitability_flags.length === 0 ? <Empty>No flags.</Empty> : <ul className="space-y-2">{plan.suitability_flags.map((f) => <FlagItem key={f.code + (f.goal || "")} f={f} />)}</ul>}
          {plan.requests.length > 0 && (
            <div className="mt-4">
              <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-3">Client requests screened</div>
              <ul className="space-y-2">
                {plan.requests.map((r) => (
                  <li key={r.request} className={`rounded-lg p-2 text-sm ${r.blocked ? "bg-red-50" : "bg-plane"}`}>
                    “{r.request}”
                    <div className="mt-1 text-[11px] text-ink-2">{r.blocked ? "REFUSED" : r.rule_action.toUpperCase()} · rules: {r.rule_hits.map((h) => h.code).join(", ") || "none"}
                      {r.suitability_blocks?.length ? ` · suitability: ${r.suitability_blocks.join(", ")}` : ""} · classifier: {r.classifier.category} ({r.classifier.risk_level})</div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>

      <Card title="10-year backtest of the long-term fund mix">
        {!bt ? <Empty>No backtest available.</Empty> : (
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <ResponsiveContainer width="100%" height={240}>
                <LineChart data={bt.growth_of_1}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="date" tickLine={false} tickFormatter={(d: string) => d.slice(0, 4)} minTickGap={48} />
                  <YAxis domain={["auto", "auto"]} tickLine={false} axisLine={false} width={48} tickFormatter={(v: number) => `₹${v.toFixed(1)}`} />
                  <Tooltip content={<ChartTip fmt={(v) => `₹${v.toFixed(2)}`} labelFmt={(l) => `Month ending ${l}`} />} />
                  <Line type="monotone" dataKey="value" name="Growth of ₹1" stroke={SERIES[0]} dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <Stat label="CAGR" value={pct(bt.cagr)} sub={`${bt.start} → ${bt.end}`} />
              <Stat label="Volatility (ann.)" value={pct(bt.annual_volatility)} />
              <Stat label="Max drawdown (monthly)" value={pct(bt.max_drawdown_monthly)} />
              <Stat label="Worst calendar year" value={pct(bt.worst_calendar_year.return)} sub={String(bt.worst_calendar_year.year)} />
              <Stat label={`SIP ${inr(bt.sip_monthly)}/mo XIRR`} value={pct(bt.sip_xirr)} sub={`${inr(bt.sip_invested, { compact: true })} → ${inr(bt.sip_final_value, { compact: true })}`} />
              <div className="col-span-2 text-[11px] text-ink-3">
                Annual rebalance. Months before a fund existed use the sleeve's peer-median return (disclosed):{" "}
                {Object.entries(bt.spliced_months).filter(([, n]) => n > 0).map(([c, n]) => `${bt.funds?.[c] || c}: ${n} mo`).join("; ") || "none"}.
                Past performance may or may not be sustained in future.
              </div>
            </div>
          </div>
        )}
      </Card>

      <Card title="Client narrative (passes the output filter)">
        <p className="whitespace-pre-line text-sm leading-relaxed text-ink-2">{plan.narrative}</p>
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Adviser decision" className="lg:col-span-2">
          <div className="grid gap-3 md:grid-cols-2">
            <div className="flex flex-col gap-1"><label>Your name (recorded in the audit log)</label><input value={adviser} onChange={(e) => setAdviser(e.target.value)} placeholder="e.g. Priya Shah, RIA" /></div>
            <div className="flex flex-col gap-1"><label>Comment</label><input value={comment} onChange={(e) => setComment(e.target.value)} /></div>
          </div>
          {needsAck.length > 0 && (
            <label className="mt-3 flex items-start gap-2 text-sm text-ink-2">
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-0.5" />
              I have reviewed and accept responsibility for: {needsAck.map((f) => f.code).join(", ")}
            </label>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button onClick={() => act("approve")} disabled={busy || !adviser || p.status !== "PENDING_REVIEW" || p.open_blocks.length > 0 || (needsAck.length > 0 && !ack)}>Approve v{p.current_version}</Button>
            <Button kind="secondary" onClick={() => act("request-changes")} disabled={busy || !adviser || p.status !== "PENDING_REVIEW"}>Request changes</Button>
            <Button kind="danger" onClick={() => act("reject")} disabled={busy || !adviser || !["PENDING_REVIEW", "CHANGES_REQUESTED"].includes(p.status)}>Reject</Button>
          </div>
          <p className="mt-2 text-xs text-ink-3">The server enforces these rules too: approval needs a named human, acknowledged flags and no open BLOCK flags.</p>
        </Card>

        <Card title="History">
          <ul className="space-y-2 text-xs">
            {p.versions.map((v) => (
              <li key={v.version} className="rounded bg-plane p-2">
                <b>v{v.version}</b> by {v.created_by} · {dt(v.created_at)}
                {v.diff && v.diff.length > 0 && <ul className="mt-1 list-disc pl-4 text-ink-2">{v.diff.map((d: any, i: number) => <li key={i}>{d.goal} / {d.sleeve}: {d.change} {d.from ? `${d.from} → ` : ""}{d.to || ""}</li>)}</ul>}
                {v.edits?.note && <div className="mt-1 text-ink-2">Note: {v.edits.note}</div>}
              </li>
            ))}
            {p.approvals.map((a, i) => <li key={i} className="px-2"><b>{a.action}</b> v{a.version}: {a.from} → {a.to} by {a.actor} · {dt(a.at)}{a.comment ? ` · “${a.comment}”` : ""}</li>)}
          </ul>
        </Card>
      </div>
    </div>
  );
}
