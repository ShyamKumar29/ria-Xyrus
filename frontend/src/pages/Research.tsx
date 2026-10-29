import { FormEvent, useEffect, useRef, useState } from "react";
import { get, post, ResearchAnswer } from "../api";
import { Button, Card, PageHeader } from "../components/ui";

const EXAMPLES = [
  "What is the expense ratio of Parag Parikh Flexi Cap Fund direct plan?",
  "What is the YTM of Kotak Corporate Bond Fund?",
  "Who manages Axis Liquid Fund?",
  "What is the exit load of Kotak Small Cap Fund?",
  "What will the NAV of Parag Parikh Flexi Cap Fund be in 2028?",
  "Guarantee me 20% returns in a flexi cap fund",
];

const ROUTE_LABEL: Record<string, string> = {
  structured_fact: "Extracted fact · re-verified on page",
  spatial_lookup: "Read from page layout · verified",
  amfi_dataset: "AMFI dataset",
  extractive: "Quoted from document",
  llm_verified: "LLM draft · numbers verified",
  guardrail_block: "Refused by guardrails",
  forecast_refusal: "Forecast refused",
  historical_not_in_library: "Abstained: not in library",
  abstain: "Abstained",
  no_documents: "Abstained: no documents",
  no_fund: "Abstained: fund not found",
  ambiguous_fund: "Which fund?",
  sebi: "SEBI regulations",
};

interface Docs { documents: { id: string; title?: string; doc_type: string; doc_date: string; amc?: string; url?: string }[]; sebi_documents: { id: string; title: string }[]; funds: string[] }

export default function Research() {
  const [q, setQ] = useState("");
  const [msgs, setMsgs] = useState<ResearchAnswer[]>([]);
  const [busy, setBusy] = useState(false);
  const [docs, setDocs] = useState<Docs | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => { get<Docs>("/docs").then(setDocs).catch(() => {}); }, []);
  // scroll only the chat box, never the page
  useEffect(() => { const el = box.current; if (el && msgs.length) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" }); }, [msgs]);

  async function ask(text: string, e?: FormEvent) {
    e?.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    try {
      const r = await post<ResearchAnswer>("/research/ask", { question: text });
      setMsgs((m) => [...m, r]);
      setQ("");
    } catch (err: any) {
      setMsgs((m) => [...m, { question: text, answer: `Error: ${err.message}`, citations: [], abstained: true, route: "error" }]);
    } finally { setBusy(false); }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-4">
      <div className="space-y-4 lg:col-span-3">
        <PageHeader eyebrow="Cited · verified · abstains when unsure" title="Fund research"
          sub="Answers come only from the fund documents and AMFI files in our library, with page citations. If it isn't there, the assistant says so." />
        <Card>
          <div ref={box} className="max-h-[60vh] min-h-[200px] space-y-4 overflow-y-auto pr-1">
            {msgs.length === 0 && (
              <div className="flex flex-wrap gap-2">
                {EXAMPLES.map((x) => <button key={x} onClick={() => ask(x)} className="rounded-full bg-white px-3 py-1.5 text-xs text-ink-2 ring-1 ring-hair hover:bg-brand-50 hover:text-brand-700 hover:ring-brand-200">{x}</button>)}
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className="space-y-1">
                <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-brand-600 px-3 py-2 text-sm text-white">{m.question}</div>
                <div className={`max-w-[90%] rounded-2xl rounded-bl-sm px-3 py-2 text-sm ${m.route === "guardrail_block" ? "bg-[#fbe9e9] text-[#7d1f1f]" : m.abstained ? "bg-[#fff4dc] text-[#5c3b00]" : "bg-plane text-ink ring-1 ring-hair"}`}>
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide opacity-70">{ROUTE_LABEL[m.route] || m.route}</div>
                  <p className="whitespace-pre-line">{m.answer}</p>
                  {m.candidates && m.candidates.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">{m.candidates.map((c) => <button key={c.code} onClick={() => ask(m.question.replace(/\?$/, "") + ` (${c.name})?`)} className="rounded-full bg-white px-2 py-0.5 text-xs ring-1 ring-slate-300 hover:bg-plane">{c.name}</button>)}</div>
                  )}
                  {m.citations.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {m.citations.map((c, j) => c.url
                        ? <a key={j} href={c.url} target="_blank" rel="noreferrer" className="rounded bg-white px-1.5 py-0.5 text-[11px] text-brand-700 ring-1 ring-brand-100 hover:bg-brand-50">[{j + 1}] {c.doc_id}{c.page ? ` p.${c.page}` : ""}</a>
                        : <span key={j} className="rounded bg-white px-1.5 py-0.5 text-[11px] text-ink-2 ring-1 ring-slate-200" title={String(c.file || "")}>[{j + 1}] {c.label || c.doc_id}</span>)}
                    </div>
                  )}
                  {m.verifier_log && <details className="mt-1 text-[11px] text-ink-3"><summary className="cursor-pointer">verifier</summary><pre className="whitespace-pre-wrap">{JSON.stringify(m.verifier_log, null, 1)}</pre></details>}
                </div>
              </div>
            ))}
          </div>
          <form onSubmit={(e) => ask(q, e)} className="mt-3 flex gap-2">
            <input className="flex-1" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about a fund: TER, exit load, managers, benchmark, AUM, YTM…" />
            <Button type="submit" disabled={busy || !q.trim()}>{busy ? "…" : "Ask"}</Button>
          </form>
        </Card>
      </div>
      <Card title="Library">
        <ul className="space-y-2 text-xs">
          {docs?.documents.map((d) => (
            <li key={d.id}><a className="text-brand-700 hover:underline" href={`/api/docs/${d.id}/pdf`} target="_blank" rel="noreferrer">{d.title || `${(d.amc || "").replace(/ Mutual Fund$/, "")} ${d.doc_type}`}</a>
              <div className="text-ink-3">{d.doc_type} · data as of {d.doc_date}</div></li>
          ))}
          {docs?.sebi_documents.map((d) => <li key={d.id}><a className="text-brand-700 hover:underline" href={`/api/docs/${d.id}/pdf`} target="_blank" rel="noreferrer">{d.title}</a></li>)}
        </ul>
        {docs && <p className="mt-3 text-[11px] text-ink-3">{docs.funds.length} funds have pages in the library.</p>}
      </Card>
    </div>
  );
}
