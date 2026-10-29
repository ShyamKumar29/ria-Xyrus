import { Ban, CheckCircle2, Eye, FilePlus2, MessageSquareText, PencilLine, Send, ShieldAlert, UserPlus, XCircle } from "lucide-react";
import { ReactNode } from "react";
import type { AuditRow } from "./api";

export type Category = "intake" | "draft" | "decision" | "edit" | "guardrail" | "refused" | "research" | "client";

export const CATEGORIES: Record<Category, { label: string; tone: string }> = {
  intake: { label: "Intake", tone: "bg-slate-100 text-ink-2" },
  draft: { label: "Plan drafted", tone: "bg-brand-50 text-brand-700" },
  decision: { label: "Decisions", tone: "bg-[#e7f6e7] text-[#006300]" },
  edit: { label: "Edits", tone: "bg-slate-100 text-ink-2" },
  guardrail: { label: "Guardrails", tone: "bg-[#fbe9e9] text-[#a42a2a]" },
  refused: { label: "Refused actions", tone: "bg-[#fdeee7] text-[#9a4320]" },
  research: { label: "Research", tone: "bg-slate-100 text-ink-2" },
  client: { label: "Client views", tone: "bg-slate-100 text-ink-2" },
};

const TONE = {
  good: "bg-[#e7f6e7] text-[#006300]", warning: "bg-[#fff4dc] text-[#7a4f00]", serious: "bg-[#fdeee7] text-[#9a4320]",
  critical: "bg-[#fbe9e9] text-[#a42a2a]", brand: "bg-brand-50 text-brand-700", neutral: "bg-slate-100 text-ink-2",
};

/** Icon-tile colour = what happened (status semantics), not the category. */
export function tone(a: AuditRow): string {
  const d = a.details || {};
  if (a.action.endsWith(".refused")) return TONE.serious;
  if (a.action === "plan.approve") return TONE.good;
  if (a.action === "plan.reject" || a.action === "guardrail.input_block") return TONE.critical;
  if (a.action === "plan.request_changes") return TONE.serious;
  if (a.action === "plan.generate") return TONE.brand;
  if (a.action === "guardrail.suitability_flag") return d.severity === "block" ? TONE.critical : d.severity === "warn" ? TONE.warning : TONE.neutral;
  if (a.action === "guardrail.client_request") return d.blocked ? TONE.critical : TONE.warning;
  if (a.action === "research.ask" && d.route === "guardrail_block") return TONE.critical;
  return TONE.neutral;
}

export function category(a: AuditRow): Category {
  const x = a.action;
  if (x.endsWith(".refused")) return "refused";
  if (x.startsWith("guardrail.")) return "guardrail";
  if (x === "client.create") return "intake";
  if (x === "plan.generate") return "draft";
  if (x === "plan.edit") return "edit";
  if (x.startsWith("plan.")) return "decision";
  if (x.startsWith("research.")) return "research";
  if (x.startsWith("client_preview")) return "client";
  return "edit";
}

export function icon(a: AuditRow, size = 15): ReactNode {
  const x = a.action;
  if (x.endsWith(".refused")) return <Ban size={size} />;
  if (x.startsWith("guardrail.")) return <ShieldAlert size={size} />;
  if (x === "client.create") return <UserPlus size={size} />;
  if (x === "plan.generate") return <FilePlus2 size={size} />;
  if (x === "plan.submit") return <Send size={size} />;
  if (x === "plan.approve") return <CheckCircle2 size={size} />;
  if (x === "plan.reject") return <XCircle size={size} />;
  if (x === "plan.edit" || x === "plan.request_changes") return <PencilLine size={size} />;
  if (x.startsWith("research.")) return <MessageSquareText size={size} />;
  if (x.startsWith("client_preview")) return <Eye size={size} />;
  return <PencilLine size={size} />;
}

export const actorName = (actor: string) => (actor === "copilot" ? "Co-pilot" : actor ? actor[0].toUpperCase() + actor.slice(1) : actor);
const who = (a: AuditRow) => actorName(a.actor);

/** One plain-English sentence per event. Built only from fields stored in the audit row. */
export function sentence(a: AuditRow): string {
  const d = a.details || {};
  const ref = `${a.entity} #${a.entity_id}`;
  switch (a.action) {
    case "client.create": return `${who(a)} started an intake for client #${a.entity_id}${d.persona_id ? ` (${String(d.persona_id).replace(/_/g, " ")})` : ""}`;
    case "plan.generate": return `${who(a)} drafted plan #${a.entity_id}${d.flags?.length ? ` with ${d.flags.length} flag${d.flags.length > 1 ? "s" : ""}` : ""}`;
    case "plan.submit": return `${who(a)} sent plan #${a.entity_id} v${d.version} for adviser review`;
    case "plan.approve": return `${who(a)} approved plan #${a.entity_id} v${d.version}${d.acknowledged_flags ? ", flags acknowledged" : ""}`;
    case "plan.request_changes": return `${who(a)} requested changes to plan #${a.entity_id}`;
    case "plan.reject": return `${who(a)} rejected plan #${a.entity_id}`;
    case "plan.edit": return `${who(a)} saved plan #${a.entity_id} as v${d.version}${d.diff?.length ? ` (${d.diff.length} change${d.diff.length > 1 ? "s" : ""})` : ""}`;
    case "guardrail.suitability_flag": return `Suitability flag ${d.code} (${d.severity}) on plan #${a.entity_id}`;
    case "guardrail.client_request": return `Client request screened on plan #${a.entity_id}: “${String(d.request || "").slice(0, 70)}”`;
    case "guardrail.input_block": return `Research question blocked: “${String(d.question || "").slice(0, 70)}”`;
    case "research.ask": return `${who(a)} asked: “${String(d.question || "").slice(0, 80)}”${d.abstained ? " (abstained)" : ""}`;
    case "client_preview.view": return `Client opened approved plan #${a.entity_id} v${d.version}`;
    default:
      if (a.action.endsWith(".refused")) return `${who(a)} tried to ${a.action.split(".")[1].replace("_", " ")} ${ref}: refused (${d.reason})`;
      return `${who(a)} · ${a.action} · ${ref}`;
  }
}

export function planLink(a: AuditRow): string | null {
  return a.entity === "plan" && a.entity_id ? `/plans/${a.entity_id}` : null;
}
