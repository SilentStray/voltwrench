import { useEffect, useState } from "react";
import { api, type AskResponse, type Source } from "../api";
import type { Ctx } from "../App";
import AnswerView from "../components/AnswerView";
import DocPanel from "../components/DocPanel";
import { ErrorText, Spinner } from "../components/common";

export default function Assistant({ ctx }: { ctx: Ctx }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [r, setR] = useState<AskResponse | null>(null);
  const [useLlm, setUseLlm] = useState(true);
  const [open, setOpen] = useState<{ doc: string; chunk?: number } | null>(null);
  const [history, setHistory] = useState<any[]>([]);
  useEffect(() => { api.get<any[]>("/api/qa?limit=15").then(setHistory).catch(() => {}); }, [r]);

  async function ask(question = q) {
    if (!question.trim()) return;
    setBusy(true); setErr(null); setOpen(null);
    try { setR(await api.post<AskResponse>("/api/ask", { question, vehicle_id: ctx.vehicleId, use_llm: useLlm })); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }
  const openSource = (s: Source) => setOpen({ doc: s.document.id, chunk: s.chunk_id });

  return (
    <div>
      <h1>Ask the manuals</h1>
      <div className="card">
        <label htmlFor="q" style={{ marginTop: 0 }}>Question <span className="hint">e.g. a torque value, a procedure, a correction code</span></label>
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input id="q" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask()}
            placeholder="What is the torque for the front brake caliper bolts?" />
          <button className="primary" onClick={() => ask()} disabled={busy}>{busy ? <Spinner /> : "Ask"}</button>
        </div>
        <label className="row small" style={{ fontWeight: 400 }}>
          <input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />
          Use local AI to summarise (off = documentation search only)</label>
        {!ctx.vehicleId && <p className="small" style={{ color: "var(--warn)" }}>No car selected — results won't be filtered to your vehicle.</p>}
        <ErrorText error={err} />
      </div>
      {busy && <div className="card"><Spinner label="Searching and verifying… (the first question can take a minute while the model loads)" /></div>}
      {r && (
        <div className={open ? "split" : ""}>
          <div><AnswerView r={r} onOpenSource={openSource} /></div>
          {open && <div className="sticky"><DocPanel docId={open.doc} chunkId={open.chunk} vehicleId={ctx.vehicleId}
            onOpen={(d) => setOpen({ doc: d })} onClose={() => setOpen(null)} /></div>}
        </div>
      )}
      {!r && history.length > 0 && (
        <div className="card"><h3 style={{ marginTop: 0 }}>Recent questions</h3>
          <ul>{history.map((h) => <li key={h.id}><a href="#" onClick={async (e) => { e.preventDefault(); const x = await api.get<any>(`/api/qa/${h.id}`); setQ(x.question); setR(x.response); }}>{h.question}</a> <span className="muted small">{h.created_at}</span></li>)}</ul>
        </div>
      )}
    </div>
  );
}
