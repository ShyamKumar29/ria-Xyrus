import { ArrowRight, Inbox, Lock, MapPin, Search, Target, Wallet } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { get, PlanListRow } from "../api";
import { AllocationBar, Avatar, BucketPill, Card, Empty, FlagChip, PageHeader, StatusBadge, Tabs } from "../components/ui";
import { inr, since } from "../fmt";

type Tab = "ALL" | "PENDING_REVIEW" | "CHANGES_REQUESTED" | "APPROVED" | "REJECTED";
type Sort = "waiting" | "recent" | "sip" | "flags";

function SipGauge({ sip, surplus }: { sip: number; surplus: number }) {
  const f = surplus > 0 ? sip / surplus : sip > 0 ? 2 : 0;
  const over = f > 1.0001;
  return (
    <div>
      <div className="flex items-baseline justify-between text-xs">
        <span className="num font-semibold text-ink">{inr(sip)}<span className="font-normal text-ink-3">/mo</span></span>
        <span className={`num ${over ? "font-semibold text-[#a42a2a]" : "text-ink-3"}`}>{surplus > 0 ? `${Math.round(f * 100)}% of surplus` : "no surplus"}</span>
      </div>
      <div className="mt-1.5 h-1.5 w-full rounded-full bg-plane">
        <div className="h-full rounded-full" style={{ width: `${Math.min(1, f) * 100}%`, background: over ? "#d03b3b" : "#1f7a70" }} />
      </div>
    </div>
  );
}

function PlanCard({ p }: { p: PlanListRow }) {
  const sev = { block: 0, warn: 1, info: 2 };
  const flags = [...p.flags].sort((a, b) => sev[a.severity] - sev[b.severity]);
  const waiting = p.status === "PENDING_REVIEW" || p.status === "CHANGES_REQUESTED";
  return (
    <li className="group rounded-2xl border border-hair bg-white shadow-card transition hover:border-brand-200 hover:shadow-lift">
      <div className="grid gap-5 p-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.2fr)_auto] lg:items-center lg:gap-8">
        {/* who */}
        <div className="flex min-w-0 items-start gap-3.5">
          <Avatar name={p.client_name} size={46} />
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate text-[15px] font-semibold text-ink">{p.client_name}</span>
              <span className="text-xs text-ink-3">#{p.id} · v{p.version}</span>
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
              <span>{p.age} years</span>
              {p.city && <span className="inline-flex items-center gap-1"><MapPin size={12} />{p.city}</span>}
              <span className="inline-flex items-center gap-1"><Target size={12} />{p.goals} goal{p.goals !== 1 ? "s" : ""}</span>
            </div>
            <div className="truncate text-xs text-ink-2">{p.occupation}</div>
          </div>
        </div>

        {/* profile + money */}
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2"><BucketPill bucket={p.core_bucket} /><StatusBadge status={p.status} /></div>
          <div><div className="mb-1 flex items-center gap-1 text-[11px] text-ink-3"><Wallet size={12} />Goal SIPs vs monthly surplus</div><SipGauge sip={p.total_sip} surplus={p.monthly_surplus} /></div>
        </div>

        {/* mix + flags */}
        <div className="space-y-3">
          <div><div className="mb-1.5 text-[11px] text-ink-3">Proposed fund mix (by money)</div><AllocationBar mix={p.sleeve_mix} /></div>
          {flags.length > 0 && <div className="flex flex-wrap gap-1.5">{flags.map((f) => <FlagChip key={f.code} code={f.code} severity={f.severity} />)}</div>}
        </div>

        {/* action */}
        <div className="flex flex-row items-center justify-between gap-3 border-t border-hair pt-4 lg:flex-col lg:items-end lg:border-0 lg:pt-0">
          <div className="text-right text-xs text-ink-3">
            {p.status === "APPROVED" ? <>Approved {since(p.approved_at)}<div className="text-ink-2">by {p.approved_by}</div></>
              : <>{waiting ? "Waiting" : "Updated"} {since(p.updated_at)}</>}
          </div>
          {p.open_blocks > 0 && <span className="inline-flex items-center gap-1 rounded-md bg-[#fbe9e9] px-2 py-1 text-[11px] font-medium text-[#a42a2a]"><Lock size={12} />Locked: {p.open_blocks} block</span>}
          <Link to={`/plans/${p.id}`}
            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3.5 py-2 text-sm font-medium transition ${waiting ? "bg-brand-600 text-white hover:bg-brand-700" : "bg-white text-ink ring-1 ring-hair hover:bg-plane"}`}>
            {waiting ? "Review plan" : "Open"}<ArrowRight size={15} />
          </Link>
        </div>
      </div>
    </li>
  );
}

export default function Queue() {
  const [rows, setRows] = useState<PlanListRow[] | null>(null);
  const [tab, setTab] = useState<Tab>("PENDING_REVIEW");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>("waiting");

  useEffect(() => { get<PlanListRow[]>("/plans").then(setRows).catch(() => setRows([])); }, []);

  const count = (s: Tab) => (rows || []).filter((p) => s === "ALL" || p.status === s).length;
  const shown = useMemo(() => {
    const r = (rows || []).filter((p) => (tab === "ALL" || p.status === tab)
      && (!q || `${p.client_name} ${p.city} ${p.occupation} ${p.core_bucket} ${p.flags.map((f) => f.code).join(" ")}`.toLowerCase().includes(q.toLowerCase())));
    const by: Record<Sort, (a: PlanListRow, b: PlanListRow) => number> = {
      waiting: (a, b) => a.updated_at.localeCompare(b.updated_at),
      recent: (a, b) => b.updated_at.localeCompare(a.updated_at),
      sip: (a, b) => b.total_sip - a.total_sip,
      flags: (a, b) => b.open_blocks - a.open_blocks || b.flags.length - a.flags.length,
    };
    return [...r].sort(by[sort]);
  }, [rows, tab, q, sort]);

  return (
    <div>
      <PageHeader eyebrow="Human in the loop" title="Approval queue"
        sub="Every plan the co-pilot drafts lands here. Approving needs your name, acknowledged flags and no open BLOCK flags." />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <Tabs value={tab} onChange={setTab} items={[
          { value: "PENDING_REVIEW", label: "In review", count: count("PENDING_REVIEW") },
          { value: "CHANGES_REQUESTED", label: "Changes requested", count: count("CHANGES_REQUESTED") },
          { value: "APPROVED", label: "Approved", count: count("APPROVED") },
          { value: "REJECTED", label: "Rejected", count: count("REJECTED") },
          { value: "ALL", label: "All", count: count("ALL") },
        ]} />
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" />
            <input className="w-64 pl-9" placeholder="Search client, city, flag…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort">
            <option value="waiting">Longest waiting</option>
            <option value="recent">Most recent</option>
            <option value="flags">Most flags</option>
            <option value="sip">Largest SIP</option>
          </select>
        </div>
      </div>

      {rows === null ? <Card><p className="text-sm text-ink-3">Loading…</p></Card>
        : shown.length === 0 ? <Empty icon={<Inbox size={24} />}>{q ? "No plans match your search." : "Nothing here right now."}</Empty>
        : <ul className="space-y-4">{shown.map((p) => <PlanCard key={p.id} p={p} />)}</ul>}
    </div>
  );
}
