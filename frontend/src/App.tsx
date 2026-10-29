import { ClipboardCheck, Eye, LayoutDashboard, MessagesSquare, ScrollText, ShieldCheck, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { get } from "./api";
import Audit from "./pages/Audit";
import ClientPreview from "./pages/ClientPreview";
import Dashboard from "./pages/Dashboard";
import Intake from "./pages/Intake";
import PlanReview from "./pages/PlanReview";
import Queue from "./pages/Queue";
import Research from "./pages/Research";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/intake", label: "New client", icon: UserPlus },
  { to: "/queue", label: "Approval queue", icon: ClipboardCheck, badge: true },
  { to: "/research", label: "Fund research", icon: MessagesSquare },
  { to: "/client", label: "Client preview", icon: Eye },
  { to: "/audit", label: "Audit log", icon: ScrollText },
];

function Logo() {
  return (
    <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="9" fill="#1f7a70" />
      <path d="M9 9l14 14M23 9L9 23" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      <circle cx="16" cy="16" r="3.2" fill="#a8d6cd" />
    </svg>
  );
}

export default function App() {
  const [pending, setPending] = useState<number | null>(null);
  const [fresh, setFresh] = useState<{ nav_as_of: string; documents: number } | null>(null);
  const [llm, setLlm] = useState<string>("none");
  const loc = useLocation();

  // new page starts at the top, not wherever the last page was scrolled to
  useEffect(() => { window.scrollTo(0, 0); }, [loc.pathname]);
  useEffect(() => {
    get<{ plans_by_status: Record<string, number> }>("/metrics").then((m) => setPending(m.plans_by_status.PENDING_REVIEW || 0)).catch(() => {});
  }, [loc.pathname]);
  useEffect(() => {
    get<any>("/meta").then((m) => setFresh(m.data_freshness)).catch(() => {});
    get<any>("/health").then((h) => setLlm(h.llm_provider)).catch(() => {});
  }, []);

  return (
    <div className="min-h-screen overflow-x-clip lg:pl-64">
      <aside className="z-20 flex flex-col border-b border-hair bg-white lg:fixed lg:inset-y-0 lg:left-0 lg:w-64 lg:overflow-y-auto lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <Logo />
          <div className="leading-tight">
            <div className="text-[15px] font-bold tracking-tight text-ink">Xyrus</div>
            <div className="text-[11px] text-ink-3">RIA Co-pilot</div>
          </div>
        </div>
        <nav className="no-scrollbar flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:overflow-visible lg:pb-0">
          {NAV.map(({ to, label, icon: Icon, badge }) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => `group flex shrink-0 items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${isActive ? "bg-brand-50 font-medium text-brand-700" : "text-ink-2 hover:bg-plane hover:text-ink"}`}>
              {({ isActive }) => (<>
                <Icon size={17} className={isActive ? "text-brand-600" : "text-ink-3 group-hover:text-ink-2"} />
                <span>{label}</span>
                {badge && pending ? <span className="ml-auto rounded-full bg-warning px-1.5 text-[11px] font-semibold text-ink">{pending}</span> : null}
              </>)}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden space-y-3 p-4 pt-6 lg:block">
          <div className="rounded-xl bg-brand-800 p-4 text-white">
            <div className="flex items-center gap-2 text-sm font-semibold"><ShieldCheck size={16} className="text-brand-200" />Human in the loop</div>
            <p className="mt-1.5 text-xs leading-relaxed text-brand-100/80">Nothing reaches a client until a named adviser approves it. The server enforces this.</p>
          </div>
          <dl className="space-y-1.5 px-1 text-[11px] text-ink-3">
            <div className="flex justify-between"><dt>AMFI NAV as of</dt><dd className="font-medium text-ink-2">{fresh?.nav_as_of ?? "—"}</dd></div>
            <div className="flex justify-between"><dt>Fund documents</dt><dd className="font-medium text-ink-2">{fresh?.documents ?? "—"}</dd></div>
            <div className="flex justify-between"><dt>Engine</dt><dd className="font-medium text-ink-2">deterministic{llm !== "none" ? ` + ${llm}` : ""}</dd></div>
          </dl>
        </div>
      </aside>
      <main className="mx-auto w-full min-w-0 max-w-[1760px] px-4 py-8 sm:px-6 lg:px-8">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/intake" element={<Intake />} />
          <Route path="/queue" element={<Queue />} />
          <Route path="/plans/:id" element={<PlanReview />} />
          <Route path="/research" element={<Research />} />
          <Route path="/client" element={<ClientPreview />} />
          <Route path="/client/:clientId" element={<ClientPreview />} />
          <Route path="/audit" element={<Audit />} />
        </Routes>
      </main>
    </div>
  );
}
