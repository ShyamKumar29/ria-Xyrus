// Thin typed client for the FastAPI backend (proxied at /api by Vite).

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(r.status, detail);
  }
  return r.json() as Promise<T>;
}

export const get = <T>(path: string) => req<T>(path);
export const post = <T>(path: string, body: unknown) => req<T>(path, { method: "POST", body: JSON.stringify(body) });

// ---------- types (only the fields the UI uses) ----------
export type Severity = "info" | "warn" | "block";

export interface SebiCite {
  doc_id: string;
  page: number;
  excerpt: string;
  title: string;
  url: string;
}

export interface Flag {
  code: string;
  severity: Severity;
  reason: string;
  goal: string | null;
  evidence: Record<string, unknown>;
  sebi?: SebiCite | null;
}

export interface GlideRow {
  year: number;
  years_left: number;
  age: number;
  equity: number;
  debt: number;
  liquid: number;
  expected_return: number;
}

export interface Decumulation {
  buckets: Record<string, { purpose: string; amount: number } | string>;
  initial_monthly_withdrawal: number;
  initial_annual_withdrawal_rate: number;
  base: { lasts_years: number; survives: boolean };
  stress: { lasts_years: number; survives: boolean };
  sustainable_monthly_expense_today: number;
  summary: string;
}

export interface GoalPlan {
  goal: string;
  type: string;
  bucket: string;
  years: number;
  target_today?: number | null;
  target_future?: number | null;
  existing_corpus?: number | null;
  sip_monthly?: number | null;
  sip_stepup_initial?: number | null;
  sip_monthly_stress?: number | null;
  sip_months?: number;
  starts_after_months?: number;
  corpus?: number;
  equity_now: number;
  expected_return_now: number;
  weights_now: Record<string, number>;
  glide_path: GlideRow[];
  decumulation?: Decumulation;
  note?: string;
  adviser_edited?: boolean;
}

export interface FundLine {
  goal: string;
  sleeve: string;
  sleeve_label: string;
  weight: number;
  scheme_code: number;
  scheme_name: string;
  amc: string;
  plan: string;
  direct: boolean;
  ter_direct_pct: number | null;
  aum_cr: number | null;
  sip_monthly: number;
  lumpsum: number;
  alternatives: string[];
  has_documents: boolean;
  off_shortlist?: boolean;
}

export interface Backtest {
  start: string;
  end: string;
  months: number;
  cagr: number;
  annual_volatility: number;
  max_drawdown_monthly: number;
  worst_calendar_year: { year: number; return: number };
  calendar_year_returns: Record<string, number>;
  sip_monthly: number;
  sip_invested: number;
  sip_final_value: number;
  sip_xirr: number;
  spliced_months: Record<string, number>;
  weights: Record<string, number>;
  growth_of_1: { date: string; value: number }[];
  funds?: Record<string, string>;
}

export interface CapacityComponent {
  factor: string;
  score: number;
  weight: number;
  reason: string;
}

export interface Profile {
  tolerance: { score: number; components: { question: string; answer: string; score: number; weight: number }[] };
  conflict_rule: string;
  behavioural_caps: { name: string; max_bucket: string; reason: string }[];
  per_goal: {
    goal: string;
    goal_type: string;
    horizon_years: number;
    capacity: { score: number; components: CapacityComponent[]; metrics: Record<string, number> };
    tolerance_score: number;
    final_score: number;
    binding: "capacity" | "tolerance";
    bucket: string;
    behavioural_caps_applied: { name: string; from: string; to: string; reason: string }[];
    flags: string[];
  }[];
  core_bucket: string;
  core_capacity: number;
}

export interface PlanJson {
  client: Record<string, any>;
  profile: Profile;
  goals: GoalPlan[];
  cashflow: Record<string, any>;
  assumptions: Record<string, any>;
  disclaimers: Record<string, string> | string[];
  portfolio: FundLine[];
  fund_totals: { scheme_code: number; scheme_name: string; sleeve: string; sip_monthly: number; lumpsum: number; ter_direct_pct: number | null }[];
  requests: { request: string; blocked: boolean; rule_action: string; rule_hits: { code: string; reason: string }[]; classifier: any; suitability_blocks?: string[] }[];
  suitability_flags: Flag[];
  backtest: Backtest | null;
  narrative: string;
  blocked: boolean;
  meta: Record<string, any>;
}

export interface PlanRow {
  id: number;
  client_id: number;
  client_name: string;
  status: string;
  current_version: number;
  approved_version: number | null;
  approved_at: string | null;
  approved_by: string | null;
  created_at: string;
  updated_at: string;
  intake_started_at: string | null;
  plan: PlanJson;
  diff: any[] | null;
  open_blocks: Flag[];
  versions: { version: number; created_by: string; created_at: string; edits: any; diff: any[] | null }[];
  approvals: { action: string; from: string; to: string; actor: string; comment: string; version: number; at: string }[];
}

export interface PlanListRow {
  id: number;
  client_id: number;
  client_name: string;
  status: string;
  version: number;
  created_at: string;
  updated_at: string;
  core_bucket: string;
  flags: { code: string; severity: Severity }[];
  total_sip: number;
  intake_started_at: string | null;
  approved_at: string | null;
  approved_by: string | null;
  persona_id: string | null;
  age: number;
  city: string;
  occupation: string;
  open_blocks: number;
  goals: number;
  monthly_surplus: number;
  sleeve_mix: Record<string, number>;
}

export interface AuditRow {
  id: number;
  ts: string;
  actor: string;
  action: string;
  entity: string;
  entity_id: string;
  inputs_hash: string | null;
  details: any;
}

export interface ModelPortfolio {
  bucket: string;
  cagr: number;
  annual_volatility: number;
  max_drawdown_monthly: number;
  worst_calendar_year: number;
  worst_calendar_year_return: number;
  sip_xirr: number;
  start: string;
  end: string;
  allocation: Record<string, number>;
  growth_of_1: { date: string; value: number }[];
}

export interface Citation {
  doc_id: string;
  page?: number | null;
  url?: string;
  title?: string;
  label?: string;
  excerpt?: string;
  as_of?: string;
  [k: string]: unknown;
}

export interface ResearchAnswer {
  question: string;
  answer: string;
  citations: Citation[];
  abstained: boolean;
  route: string;
  fund?: { scheme_code: number; scheme_name: string } | null;
  intent?: string | null;
  freshness?: string | null;
  verifier_log?: any;
  guardrail?: { hits: { code: string; reason: string }[] };
  candidates?: { code: number; name: string }[];
}
