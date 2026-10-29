import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { get } from "../api";
import { AllocationBar, Card, Empty, Stat } from "../components/ui";
import { dt, inr, pct, yrs } from "../fmt";

interface ClientRow { id: number; name: string; latest_plan: { id: number; status: string; version: number } | null }

export default function ClientPreview() {
  const { clientId } = useParams();
  const nav = useNavigate();
  const [clients, setClients] = useState<ClientRow[]>([]);
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => { get<ClientRow[]>("/clients").then(setClients).catch(() => {}); }, []);
  // open on an approved client so the page is never blank when one exists
  useEffect(() => {
    if (clientId || !clients.length) return;
    const first = clients.find((c) => c.latest_plan?.status === "APPROVED");
    if (first) nav(`/client/${first.id}`, { replace: true });
  }, [clients, clientId]);
  useEffect(() => {
    setData(null); setMsg(null);
    if (!clientId) return;
    get<any>(`/client-preview/${clientId}`).then(setData).catch((e) => setMsg(e.message));
  }, [clientId]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="eyebrow mb-1">What the client sees</div>
          <h1 className="text-[26px] font-semibold leading-tight tracking-tight text-ink">Client preview</h1>
          <p className="mt-1 text-sm text-ink-2">Exactly what the client would see. The server returns only the adviser-approved version.</p>
        </div>
        <select value={clientId || ""} onChange={(e) => nav(`/client/${e.target.value}`)}>
          <option value="">Choose client…</option>
          {clients.map((c) => <option key={c.id} value={c.id}>{c.name} {c.latest_plan ? `(${c.latest_plan.status.replace("_", " ")})` : ""}</option>)}
        </select>
      </div>
      {!clientId ? <Empty>No approved plans yet. Pick a client to check what they would see.</Empty> : msg ? (
        <div className="rounded-2xl border-2 border-dashed border-[#f6dc9c] bg-[#fff8e8] p-10 text-center">
          <div className="text-lg font-semibold text-[#5c3b00]">Nothing to show yet</div>
          <p className="mt-1 text-sm text-[#7a4f00]">{msg}</p>
        </div>
      ) : !data ? <p className="text-sm text-ink-3">Loading…</p> : (
        <div className="mx-auto max-w-3xl space-y-4">
          <div className="overflow-hidden rounded-2xl border border-hair bg-white shadow-card">
            <div className="bg-gradient-to-br from-brand-700 to-brand-900 px-6 py-6 text-white">
              <div className="text-xs font-medium uppercase tracking-wider text-brand-200">Xyrus · fee-only SEBI-registered adviser</div>
              <h2 className="mt-1 text-2xl font-semibold">Your financial plan, {data.client_name}</h2>
              <div className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2.5 py-1 text-xs text-brand-100">Approved by {data.approved_by} · {dt(data.approved_at)} · v{data.version}</div>
            </div>
            <div className="p-6">
            <p className="whitespace-pre-line text-sm leading-relaxed text-ink-2">{data.narrative}</p>
            </div>
          </div>
          <Card title="Your goals">
            <div className="overflow-x-auto"><table>
              <thead><tr><th>Goal</th><th>When</th><th>Target</th><th>Monthly SIP</th><th>Or start at (10% step-up)</th></tr></thead>
              <tbody>{data.goals.map((g: any) => (
                <tr key={g.goal}><td>{g.goal}</td><td>{yrs(g.years)}</td><td className="tabular-nums">{g.decumulation ? `${inr(g.decumulation.initial_monthly_withdrawal)}/mo income` : inr(g.target_future, { compact: true })}</td>
                  <td className="tabular-nums">{inr(g.sip_monthly)}</td><td className="tabular-nums">{inr(g.sip_stepup_initial)}</td></tr>))}</tbody>
            </table></div>
          </Card>
          <Card title="Where your money goes (Direct plans)">
            <div className="mb-4"><AllocationBar mix={(() => {
              const m: Record<string, number> = {};
              data.fund_totals.forEach((f: any) => { m[f.sleeve] = (m[f.sleeve] || 0) + f.sip_monthly * 12 + f.lumpsum; });
              const t = Object.values(m).reduce((x, y) => x + y, 0) || 1;
              return Object.fromEntries(Object.entries(m).map(([k, v]) => [k, v / t]));
            })()} height={12} /></div>
            <div className="overflow-x-auto"><table>
              <thead><tr><th>Fund</th><th>Monthly SIP</th><th>Lump sum</th></tr></thead>
              <tbody>{data.fund_totals.map((f: any) => <tr key={f.scheme_code}><td>{f.scheme_name}</td><td className="tabular-nums">{inr(f.sip_monthly)}</td><td className="tabular-nums">{inr(f.lumpsum)}</td></tr>)}</tbody>
            </table></div>
          </Card>
          {data.backtest && (
            <Card title="How this mix behaved over the last 10 years">
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Stat label="Annual growth (CAGR)" value={pct(data.backtest.cagr)} />
                <Stat label="Worst fall (monthly)" value={pct(data.backtest.max_drawdown_monthly)} />
                <Stat label="Worst calendar year" value={pct(data.backtest.worst_calendar_year?.return)} sub={String(data.backtest.worst_calendar_year?.year ?? "")} />
                <Stat label="SIP return (XIRR)" value={pct(data.backtest.sip_xirr)} />
              </div>
              <p className="mt-2 text-xs text-ink-3">Past performance may or may not be sustained in future and is not a guarantee of future returns.</p>
            </Card>
          )}
          <p className="text-xs text-ink-3">{data.conflict_of_interest}</p>
        </div>
      )}
    </div>
  );
}
