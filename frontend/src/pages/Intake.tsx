import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { get, post, PlanRow, Profile } from "../api";
import { Gauge } from "lucide-react";
import { BucketPill, Button, Card, Empty, ErrorNote, FlagChip, PageHeader } from "../components/ui";
import { duration, SERIES, yrs } from "../fmt";

interface Question { id: string; text: string; weight: number; options: Record<string, { label: string; score: number }> }
interface Meta { questionnaire: Question[]; income_stability: string[]; conflict_rule: string; assumptions: { inflation: Record<string, { value: number }> } }
interface Persona { id: string; label: string; given: string; assumed: string; input: ClientForm }

interface GoalForm {
  name: string; type: string; years: number; target_today?: number | null; inflation_key: string; existing_corpus?: number;
  monthly_expense_today?: number | null; years_in_retirement?: number | null; corpus?: number | null; pension_monthly?: number | null; pension_indexed?: boolean;
}
interface ClientForm {
  name: string; age: number; city: string; occupation: string; income_monthly: number; other_income_monthly?: number; income_stability: string;
  expenses_monthly: number; emi_monthly: number; dependants: number; emergency_fund: number; retired: boolean; fno_trading_history: boolean;
  fno_net_losses: boolean; tolerance_answers: Record<string, string>; goals: GoalForm[]; client_requests: string[];
}

const BLANK: ClientForm = {
  name: "", age: 30, city: "", occupation: "", income_monthly: 0, income_stability: "salaried", expenses_monthly: 0, emi_monthly: 0,
  dependants: 0, emergency_fund: 0, retired: false, fno_trading_history: false, fno_net_losses: false, tolerance_answers: {},
  goals: [{ name: "Long-term wealth", type: "wealth", years: 15, inflation_key: "general" }], client_requests: [],
};
const GOAL_TYPES = ["wealth", "education", "retirement", "home", "medical", "income"];

function Num({ label, value, onChange, step = 1000 }: { label: string; value: number | null | undefined; onChange: (v: number) => void; step?: number }) {
  return (
    <div className="flex flex-col gap-1">
      <label>{label}</label>
      <input type="number" step={step} value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? 0 : Number(e.target.value))} />
    </div>
  );
}

export default function Intake() {
  const nav = useNavigate();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [personaId, setPersonaId] = useState<string>("");
  const [f, setF] = useState<ClientForm>(BLANK);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profileErr, setProfileErr] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const started = useRef(new Date());
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    get<Meta>("/meta").then(setMeta).catch((e) => setErr(String(e.message)));
    get<Persona[]>("/personas").then(setPersonas).catch(() => {});
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  // live risk profile (deterministic, server-side) as the adviser fills the form
  useEffect(() => {
    if (!f.name || f.goals.length === 0) return;
    const h = setTimeout(() => {
      post<Profile>("/profile", f).then((p) => { setProfile(p); setProfileErr(null); }).catch((e) => setProfileErr(e.message));
    }, 350);
    return () => clearTimeout(h);
  }, [f]);

  const set = <K extends keyof ClientForm>(k: K, v: ClientForm[K]) => setF((p) => ({ ...p, [k]: v }));
  const setGoal = (i: number, patch: Partial<GoalForm>) => setF((p) => ({ ...p, goals: p.goals.map((g, j) => (j === i ? { ...g, ...patch } : g)) }));

  function pickPersona(id: string) {
    setPersonaId(id);
    const p = personas.find((x) => x.id === id);
    setF(p ? JSON.parse(JSON.stringify(p.input)) : BLANK);
    started.current = new Date();
  }

  async function submit() {
    setBusy(true);
    setErr(null);
    try {
      const c = await post<{ id: number }>("/clients", { input: f, persona_id: personaId || null, intake_started_at: started.current.toISOString() });
      const p = await post<PlanRow>("/plans", { client_id: c.id });
      nav(`/plans/${p.id}`);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  const persona = useMemo(() => personas.find((p) => p.id === personaId), [personas, personaId]);
  const surplus = (f.income_monthly || 0) + (f.other_income_monthly || 0) - (f.expenses_monthly || 0) - (f.emi_monthly || 0);

  return (
    <div className="space-y-4">
      <PageHeader eyebrow="Step 1 of 3 · intake → review → approve" title="Client intake"
        sub="One screen. Fill it in with the client; the co-pilot drafts the plan for your review."
        right={<>
          <div className="rounded-xl bg-ink px-4 py-2 text-right text-white" title="Intake timer: runs from when this intake started">
            <div className="text-[10px] font-medium uppercase tracking-wider opacity-60">Intake timer</div>
            <div className="num font-mono text-lg font-semibold leading-tight">{duration((now - started.current.getTime()) / 1000)}</div>
          </div>
          <div className="flex flex-col gap-1">
            <label>Start from a PS04 persona</label>
            <select value={personaId} onChange={(e) => pickPersona(e.target.value)}>
              <option value="">Blank intake…</option>
              {personas.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </div>
        </>} />
      {persona && (
        <div className="grid gap-3 rounded-2xl border border-brand-100 bg-brand-50/60 p-4 text-sm md:grid-cols-2">
          <div><div className="eyebrow mb-1 text-brand-700">Given in PS04</div><p className="text-ink-2">{persona.given}</p></div>
          <div><div className="eyebrow mb-1 text-brand-700">Assumed by us (stated, editable)</div><p className="text-ink-2">{persona.assumed}</p></div>
        </div>
      )}
      <ErrorNote error={err} />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Client & cash flow">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <div className="col-span-2 flex flex-col gap-1"><label>Name</label><input value={f.name} onChange={(e) => set("name", e.target.value)} /></div>
              <Num label="Age" value={f.age} step={1} onChange={(v) => set("age", v)} />
              <div className="flex flex-col gap-1"><label>City</label><input value={f.city} onChange={(e) => set("city", e.target.value)} /></div>
              <div className="col-span-2 flex flex-col gap-1"><label>Occupation</label><input value={f.occupation} onChange={(e) => set("occupation", e.target.value)} /></div>
              <div className="flex flex-col gap-1"><label>Income type</label>
                <select value={f.income_stability} onChange={(e) => set("income_stability", e.target.value)}>
                  {(meta?.income_stability || []).map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}
                </select>
              </div>
              <Num label="Dependants" value={f.dependants} step={1} onChange={(v) => set("dependants", v)} />
              <Num label="Take-home income / month (₹)" value={f.income_monthly} onChange={(v) => set("income_monthly", v)} />
              <Num label="Other income / month (₹)" value={f.other_income_monthly} onChange={(v) => set("other_income_monthly", v)} />
              <Num label="Household expenses / month (₹)" value={f.expenses_monthly} onChange={(v) => set("expenses_monthly", v)} />
              <Num label="EMIs / month (₹)" value={f.emi_monthly} onChange={(v) => set("emi_monthly", v)} />
              <Num label="Liquid savings for emergencies (₹)" value={f.emergency_fund} step={10000} onChange={(v) => set("emergency_fund", v)} />
              <div className="col-span-2 flex flex-wrap items-end gap-4 pb-1 text-sm">
                {(["retired", "fno_trading_history", "fno_net_losses"] as const).map((k) => (
                  <label key={k} className="flex items-center gap-1.5 text-sm text-ink-2">
                    <input type="checkbox" checked={f[k]} onChange={(e) => set(k, e.target.checked)} /> {k === "retired" ? "Retired" : k === "fno_trading_history" ? "Trades F&O" : "Net F&O losses"}
                  </label>
                ))}
              </div>
            </div>
            <p className="mt-2 text-xs text-ink-3">Monthly surplus before goals (income − expenses − EMIs): <b className="tabular-nums">₹{surplus.toLocaleString("en-IN")}</b></p>
          </Card>

          <Card title="Goals" right={<Button kind="secondary" onClick={() => set("goals", [...f.goals, { name: "New goal", type: "wealth", years: 10, inflation_key: "general" }])}>+ Add goal</Button>}>
            <p className="mb-2 text-xs text-ink-3">An emergency-fund goal is added automatically when savings are below the reserve target.</p>
            <div className="space-y-3">
              {f.goals.map((g, i) => (
                <div key={i} className="grid grid-cols-2 gap-3 rounded-xl border border-hair bg-surface p-4 md:grid-cols-4">
                  <div className="col-span-2 flex flex-col gap-1"><label>Goal</label><input value={g.name} onChange={(e) => setGoal(i, { name: e.target.value })} /></div>
                  <div className="flex flex-col gap-1"><label>Type</label>
                    <select value={g.type} onChange={(e) => setGoal(i, { type: e.target.value })}>{GOAL_TYPES.map((t) => <option key={t}>{t}</option>)}</select>
                  </div>
                  <Num label={g.type === "income" ? "Income for (years)" : "Years to goal"} value={g.years} step={1} onChange={(v) => setGoal(i, { years: v })} />
                  <div className="flex flex-col gap-1"><label>Inflation</label>
                    <select value={g.inflation_key} onChange={(e) => setGoal(i, { inflation_key: e.target.value })}>
                      {Object.entries(meta?.assumptions.inflation || {}).map(([k, v]) => <option key={k} value={k}>{k.replace("_", " ")} ({(v.value * 100).toFixed(0)}%)</option>)}
                    </select>
                  </div>
                  <div className="flex items-end justify-end"><Button kind="ghost" onClick={() => set("goals", f.goals.filter((_, j) => j !== i))}>Remove</Button></div>
                  {["education", "home", "medical"].includes(g.type) && <Num label="Cost in today's ₹" value={g.target_today} step={100000} onChange={(v) => setGoal(i, { target_today: v })} />}
                  {g.type === "retirement" && <>
                    <Num label="Monthly expense in retirement (today's ₹)" value={g.monthly_expense_today} onChange={(v) => setGoal(i, { monthly_expense_today: v })} />
                    <Num label="Years in retirement" value={g.years_in_retirement} step={1} onChange={(v) => setGoal(i, { years_in_retirement: v })} />
                  </>}
                  {g.type === "income" && <>
                    <Num label="Corpus available (₹)" value={g.corpus} step={100000} onChange={(v) => setGoal(i, { corpus: v })} />
                    <Num label="Monthly expense (today's ₹)" value={g.monthly_expense_today} onChange={(v) => setGoal(i, { monthly_expense_today: v })} />
                    <Num label="Pension / month (₹)" value={g.pension_monthly} onChange={(v) => setGoal(i, { pension_monthly: v })} />
                  </>}
                  {g.type !== "income" && <Num label="Already saved for it (₹)" value={g.existing_corpus} step={10000} onChange={(v) => setGoal(i, { existing_corpus: v })} />}
                </div>
              ))}
            </div>
          </Card>

          <Card title="Risk tolerance questionnaire">
            <div className="grid gap-3 md:grid-cols-2">
              {(meta?.questionnaire || []).map((q) => (
                <div key={q.id} className="flex flex-col gap-1">
                  <label>{q.text}</label>
                  <select value={f.tolerance_answers[q.id] || ""} onChange={(e) => set("tolerance_answers", { ...f.tolerance_answers, [q.id]: e.target.value })}>
                    <option value="">— not answered —</option>
                    {Object.entries(q.options).map(([k, o]) => <option key={k} value={k}>{o.label}</option>)}
                  </select>
                </div>
              ))}
            </div>
          </Card>

          <Card title="Client's own requests (screened by guardrails)">
            <textarea className="w-full" rows={3} placeholder="One per line, in the client's words"
              value={f.client_requests.join("\n")} onChange={(e) => set("client_requests", e.target.value.split("\n").filter((x) => x.trim()))} />
          </Card>
        </div>

        <div className="space-y-4 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:self-start lg:overflow-y-auto lg:pb-1">
          <Card title="Live risk profile" sub="Recomputed by the server as you type">
            {!profile ? <Empty icon={<Gauge size={22} />}>{profileErr || "Enter a name and at least one goal."}</Empty> : (
              <div className="space-y-4 text-sm">
                <div className="flex items-center justify-between rounded-xl bg-plane p-3">
                  <div><div className="text-[11px] text-ink-3">Core bucket</div><div className="mt-1"><BucketPill bucket={profile.core_bucket} /></div></div>
                  <div className="text-right"><div className="text-[11px] text-ink-3">Tolerance</div><div className="num text-xl font-semibold">{profile.tolerance.score}</div></div>
                </div>
                <div className="flex gap-4 text-[11px] text-ink-2">
                  <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: SERIES[0] }} />Capacity (can afford)</span>
                  <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: SERIES[1] }} />Tolerance (can stomach)</span>
                </div>
                <ul className="space-y-4">
                  {profile.per_goal.map((g) => (
                    <li key={g.goal}>
                      <div className="mb-1.5 flex items-baseline justify-between gap-2">
                        <span className="truncate font-medium text-ink">{g.goal}</span>
                        <span className="shrink-0 text-[11px] text-ink-3">{yrs(g.horizon_years)}</span>
                      </div>
                      {[["Capacity", g.capacity.score, SERIES[0]], ["Tolerance", g.tolerance_score, SERIES[1]]].map(([k, v, c]) => (
                        <div key={k as string} className="mb-1 flex items-center gap-2">
                          <div className="h-2 flex-1 rounded-full bg-plane"><div className="h-full rounded-full" style={{ width: `${v}%`, background: c as string }} /></div>
                          <span className="num w-8 text-right text-[11px] font-medium text-ink">{Math.round(v as number)}</span>
                        </div>
                      ))}
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-3">
                        min = <b className="num text-ink">{g.final_score}</b> ({g.binding} binds) → <BucketPill bucket={g.bucket} />
                        {g.flags.map((x) => <FlagChip key={x} code={x} severity="warn" />)}
                      </div>
                    </li>
                  ))}
                </ul>
                {profile.behavioural_caps.map((c) => <p key={c.name} className="rounded-lg bg-[#fff4dc] p-2 text-xs text-[#7a4f00]">Cap: max {c.max_bucket}. {c.reason}</p>)}
                <p className="text-[11px] leading-relaxed text-ink-3">{profile.conflict_rule}</p>
              </div>
            )}
          </Card>
          <Button onClick={submit} disabled={busy || !f.name || f.goals.length === 0}>{busy ? "Drafting plan…" : "Draft plan for review →"}</Button>
          <p className="text-xs text-ink-3">The draft goes straight to your approval queue. The client sees nothing until you approve it.</p>
        </div>
      </div>
    </div>
  );
}
