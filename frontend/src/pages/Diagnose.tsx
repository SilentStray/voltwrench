import { useState } from "react";
import { api, type AskResponse, type Source, type Vehicle } from "../api";
import type { Ctx } from "../App";
import AnswerView from "../components/AnswerView";
import DiagnosticTree from "../components/DiagnosticTree";
import DocPanel from "../components/DocPanel";
import VehicleForm from "../components/VehicleForm";
import { ErrorText, Spinner } from "../components/common";

const WHEN = ["All the time", "Comes and goes", "When cold", "When hot", "While charging", "After charging",
  "While driving", "When parked", "Over bumps", "When braking", "When turning", "After a repair"];

// The main flow: 1) which car  2) what's not working  3) evidence-grounded results.
export default function Diagnose({ ctx }: { ctx: Ctx }) {
  const [step, setStep] = useState<1 | 2 | 3>(ctx.vehicleId ? 2 : 1);
  const [addingState, setAdding] = useState<boolean | null>(null);
  const adding = addingState ?? ctx.vehicles.length === 0;
  const [symptom, setSymptom] = useState("");
  const [codes, setCodes] = useState("");
  const [when, setWhen] = useState<string[]>([]);
  const [recent, setRecent] = useState("");
  const [mileage, setMileage] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [result, setResult] = useState<AskResponse | null>(null);
  const [repairId, setRepairId] = useState<number | null>(null);
  const [open, setOpen] = useState<{ doc: string; chunk?: number } | null>(null);
  const vehicle = ctx.vehicles.find((v) => v.id === ctx.vehicleId) || null;

  async function run() {
    if (!symptom.trim() && !codes.trim()) { setErr("Describe what's not working, or enter a warning/alert code."); return; }
    setBusy(true); setErr(null); setResult(null); setOpen(null);
    try {
      const title = (symptom.trim() || codes.trim()).slice(0, 80);
      const rep = await api.post<any>("/api/repairs", { title, vehicle_id: ctx.vehicleId, mileage: mileage || null });
      const add = (kind: string, text: string) => api.post(`/api/repairs/${rep.id}/entries`, { kind, text });
      if (symptom.trim()) await add("reported_symptom", symptom.trim());
      for (const c of codes.split(/[,\s]+/).filter(Boolean)) await add("diagnostic_code", c);
      if (when.length) await add("note", `Occurs: ${when.join(", ")}`);
      if (recent.trim()) await add("note", `Recent work / history: ${recent.trim()}`);
      setRepairId(rep.id);
      const question = [symptom.trim(), codes.trim() && `Alerts/codes: ${codes.trim()}`, when.length && `Occurs: ${when.join(", ")}`]
        .filter(Boolean).join(". ");
      const r = await api.post<AskResponse>("/api/ask", { question, vehicle_id: ctx.vehicleId, repair_id: rep.id });
      setResult(r); setStep(3);
      await api.post(`/api/repairs/${rep.id}/entries`, { kind: "assistant_answer", text: `Research (${r.mode}): ${r.answer?.summary ?? ""}`.slice(0, 2000) });
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  const openSource = (s: Source) => setOpen({ doc: s.document.id, chunk: s.chunk_id });

  return (
    <div>
      <h1>Diagnose a problem</h1>
      <div className="steps" aria-label="Progress">
        <span className={`s ${step === 1 ? "on" : "done"}`}>1 · Your car</span>
        <span className={`s ${step === 2 ? "on" : step > 2 ? "done" : ""}`}>2 · What's not working</span>
        <span className={`s ${step === 3 ? "on" : ""}`}>3 · What the manuals say</span>
      </div>

      {step === 1 && (
        <div className="card">
          {!adding && ctx.vehicles.length > 0 ? (
            <>
              <h2 style={{ marginTop: 0 }}>Which car?</h2>
              <div className="chips">
                {ctx.vehicles.map((v: Vehicle) => (
                  <button key={v.id} className={`chip ${v.id === ctx.vehicleId ? "on" : ""}`} onClick={() => ctx.setVehicleId(v.id)}>{v.label}</button>
                ))}
                <button className="chip" onClick={() => setAdding(true)}>+ Add a car</button>
              </div>
              <div className="row" style={{ marginTop: 16 }}>
                <button className="primary" disabled={!ctx.vehicleId} onClick={() => setStep(2)}>Continue</button>
              </div>
            </>
          ) : (
            <>
              <h2 style={{ marginTop: 0 }}>Tell us about your car</h2>
              <p className="muted">Enter the VIN (on the windshield base or driver door pillar) and/or choose the model. Anything you're not sure of can stay unknown.</p>
              <VehicleForm onSaved={async (v) => { await ctx.reloadVehicles(); ctx.setVehicleId(v.id); setAdding(false); setStep(2); }}
                onCancel={ctx.vehicles.length ? () => setAdding(false) : undefined} />
            </>
          )}
        </div>
      )}

      {step === 2 && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>What's not working?</h2>
            <span className="muted">{vehicle ? vehicle.label : "No car selected"} <button className="small" onClick={() => setStep(1)}>Change car</button></span>
          </div>
          <label htmlFor="sym">Describe the problem <span className="hint">in your own words — what you see, hear or feel</span></label>
          <textarea id="sym" value={symptom} onChange={(e) => setSymptom(e.target.value)}
            placeholder="e.g. Grinding noise from the front left wheel when braking" />
          <div className="grid2">
            <div>
              <label htmlFor="codes">Warning messages or alert codes <span className="hint">optional</span></label>
              <input id="codes" value={codes} onChange={(e) => setCodes(e.target.value)} placeholder="e.g. BMS_a066, or the message text" />
            </div>
            <div>
              <label htmlFor="mil">Odometer <span className="hint">optional</span></label>
              <input id="mil" value={mileage} onChange={(e) => setMileage(e.target.value)} placeholder="e.g. 48,200 mi" />
            </div>
          </div>
          <label>When does it happen? <span className="hint">optional</span></label>
          <div className="chips">{WHEN.map((w) => (
            <button key={w} className={`chip ${when.includes(w) ? "on" : ""}`} aria-pressed={when.includes(w)}
              onClick={() => setWhen(when.includes(w) ? when.filter((x) => x !== w) : [...when, w])}>{w}</button>
          ))}</div>
          <label htmlFor="rec">Recent repairs or anything changed? <span className="hint">optional</span></label>
          <input id="rec" value={recent} onChange={(e) => setRecent(e.target.value)} placeholder="e.g. Pads replaced last month" />
          <ErrorText error={err} />
          <div className="row" style={{ marginTop: 16 }}>
            <button className="primary" onClick={run} disabled={busy}>{busy ? <Spinner label="Searching the manuals and analysing…" /> : "Find out what the manuals say"}</button>
          </div>
          <p className="small muted" style={{ marginTop: 12 }}>Everything stays on this computer. The local AI only summarises the imported manufacturer documentation and must cite it; it will say so when the documentation doesn't cover your problem.</p>
        </div>
      )}

      {step <= 2 && <DiagnosticTree ctx={ctx} />}

      {step === 3 && result && (
        <>
          <div className="row" style={{ marginBottom: 12 }}>
            <button onClick={() => setStep(2)}>← Edit description</button>
            {repairId && <button onClick={() => ctx.go("repairs", String(repairId))}>Continue in repair project →</button>}
          </div>
          <div className={open ? "split" : ""}>
            <div><AnswerView r={result} onOpenSource={openSource} /></div>
            {open && <div className="sticky"><DocPanel docId={open.doc} chunkId={open.chunk} vehicleId={ctx.vehicleId}
              onOpen={(d) => setOpen({ doc: d })} onClose={() => setOpen(null)} /></div>}
          </div>
        </>
      )}
    </div>
  );
}
