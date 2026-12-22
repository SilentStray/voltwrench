import { useEffect, useState } from "react";
import { api, type AskResponse, type Source } from "../api";
import type { Ctx } from "../App";
import AnswerView from "../components/AnswerView";
import DocPanel from "../components/DocPanel";
import { ErrorText, Spinner } from "../components/common";

const KINDS: [string, string][] = [
  ["reported_symptom", "Symptom"], ["diagnostic_code", "Alert / code"], ["note", "Note"], ["suspected_cause", "Suspected cause"],
  ["test_required", "Test to do"], ["test_passed", "Test passed"], ["test_failed", "Test failed"], ["measurement", "Measurement"],
  ["confirmed_fault", "Confirmed fault"], ["repair_performed", "Repair performed"], ["post_repair_verification", "Post-repair verification"],
  ["part_used", "Part used"], ["cost", "Cost"],
];
const LABEL = Object.fromEntries([...KINDS, ["assistant_answer", "Research note"]]);
const COLOR: Record<string, string> = { test_failed: "danger", confirmed_fault: "danger", test_passed: "ok", post_repair_verification: "ok",
  suspected_cause: "warn", repair_performed: "info", measurement: "info" };
const STATUSES = ["open", "diagnosing", "repairing", "verifying", "closed"];

export default function Repairs({ ctx, repairId }: { ctx: Ctx; repairId: number | null }) {
  const [list, setList] = useState<any[]>([]);
  const [r, setR] = useState<any>(null);
  const [kind, setKind] = useState("note");
  const [text, setText] = useState("");
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState("");
  const [evidence, setEvidence] = useState<number[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [ans, setAns] = useState<AskResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<{ doc: string; chunk?: number } | null>(null);

  const loadList = () => api.get<any[]>("/api/repairs").then(setList);
  const load = () => repairId ? api.get<any>(`/api/repairs/${repairId}`).then(setR) : Promise.resolve(setR(null));
  useEffect(() => { loadList(); load(); setAns(null); }, [repairId]);

  async function addEntry() {
    setErr(null);
    try {
      setR(await api.post(`/api/repairs/${repairId}/entries`, { kind, text, value: value || null, unit: unit || null, evidence }));
      setText(""); setValue(""); setUnit(""); setEvidence([]);
    } catch (e: any) { setErr(e.message); }
  }
  async function askHere() {
    setBusy(true); setErr(null);
    try { setAns(await api.post<AskResponse>("/api/ask", { question: q, vehicle_id: r.vehicle_id, repair_id: r.id })); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  if (!repairId) {
    return (
      <div>
        <div className="row" style={{ justifyContent: "space-between" }}><h1>Repair projects</h1>
          <button className="primary" onClick={() => ctx.go("diagnose")}>+ New diagnosis</button></div>
        {list.length === 0 && <p className="muted">No repair projects yet. Start one from “Diagnose a problem”.</p>}
        {list.map((x) => (
          <a key={x.id} href={`#repairs/${x.id}`} className="card" style={{ display: "block", textDecoration: "none", color: "inherit" }}>
            <div className="row" style={{ justifyContent: "space-between" }}><b>{x.title}</b><span className={`pill ${x.status === "closed" ? "ok" : "info"}`}>{x.status}</span></div>
            <div className="small muted">{ctx.vehicles.find((v) => v.id === x.vehicle_id)?.label ?? "no car"} · {x.entry_count} entries · updated {x.updated_at}</div>
          </a>
        ))}
      </div>
    );
  }
  if (!r) return <Spinner />;
  const evidenceCandidates = r.entries.filter((e: any) => e.kind === "test_failed" || e.kind === "measurement");

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1 style={{ margin: 0 }}>{r.title}</h1>
        <div className="row">
          <select value={r.status} style={{ width: "auto" }} onChange={async (e) => { setErr(null); try { setR(await api.patch(`/api/repairs/${r.id}`, { status: e.target.value })); } catch (x: any) { setErr(x.message); } }}>
            {STATUSES.map((s) => <option key={s}>{s}</option>)}</select>
          <a className="btn small" href={`/api/repairs/${r.id}/print`} target="_blank" rel="noreferrer">Printable record</a>
          <button className="small" onClick={() => ctx.go("repairs")}>All projects</button>
        </div>
      </div>
      <p className="muted">{ctx.vehicles.find((v) => v.id === r.vehicle_id)?.label ?? "No car"} · mileage {r.mileage || "—"} · opened {r.created_at}</p>
      <ErrorText error={err} />
      <div className={open ? "split" : ""}>
        <div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Diagnostic log</h3>
            {r.entries.map((e: any) => (
              <div className="stmt" key={e.id}>
                <span className="mono muted">#{e.id}</span> <span className={`pill ${COLOR[e.kind] ?? "neutral"}`}>{LABEL[e.kind] ?? e.kind}</span>{" "}
                {e.text}{e.value && <b className="mono"> = {e.value} {e.unit}</b>}
                {e.evidence?.length > 0 && <span className="small muted"> (evidence: {e.evidence.map((x: number) => `#${x}`).join(", ")})</span>}
                <div className="small muted">{e.created_at}</div>
              </div>
            ))}
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Add to the log</h3>
            <div className="grid2">
              <div><label>Type</label><select value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
              <div className="grid2">
                <div><label>Value</label><input value={value} onChange={(e) => setValue(e.target.value)} placeholder="e.g. 12.4" /></div>
                <div><label>Unit</label><input value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="V, Ω, °C…" /></div>
              </div>
            </div>
            <label>Details</label>
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="What was done, measured or observed" />
            {kind === "confirmed_fault" && (
              <>
                <label>Evidence <span className="hint">a confirmed fault must reference a failed test or measurement</span></label>
                {evidenceCandidates.length === 0 ? <p className="small" style={{ color: "var(--warn)" }}>No failed tests or measurements recorded yet — record it as a suspected cause until you have one.</p>
                  : evidenceCandidates.map((e: any) => (
                    <label key={e.id} className="row small" style={{ fontWeight: 400 }}>
                      <input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={evidence.includes(e.id)}
                        onChange={(x) => setEvidence(x.target.checked ? [...evidence, e.id] : evidence.filter((i) => i !== e.id))} />
                      #{e.id} {LABEL[e.kind]}: {e.text} {e.value && `= ${e.value} ${e.unit ?? ""}`}</label>))}
              </>
            )}
            <div className="row" style={{ marginTop: 12 }}><button className="primary" onClick={addEntry} disabled={!text.trim()}>Add</button></div>
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Ask the manuals about this repair</h3>
            <p className="small muted">The log above is sent to the local AI as context (it stays on this computer).</p>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && askHere()} placeholder="What should I check next?" />
              <button className="primary" onClick={askHere} disabled={busy || !q.trim()}>{busy ? <Spinner /> : "Ask"}</button>
            </div>
          </div>
          {ans && <AnswerView r={ans} onOpenSource={(s: Source) => setOpen({ doc: s.document.id, chunk: s.chunk_id })} />}
        </div>
        {open && <div className="sticky"><DocPanel docId={open.doc} chunkId={open.chunk} vehicleId={r.vehicle_id}
          onOpen={(d) => setOpen({ doc: d })} onClose={() => setOpen(null)} /></div>}
      </div>
    </div>
  );
}
