import { useEffect, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import { ErrorText, Spinner } from "./common";

interface HistoryStep {
  nodeId: string;
  prompt: string;
  choice: string;
}

export default function DiagnosticTree({ ctx }: { ctx: Ctx }) {
  const [trees, setTrees] = useState<any[]>([]);
  const [active, setActive] = useState<any>(null);
  const [nodeId, setNodeId] = useState<string>("");
  const [history, setHistory] = useState<HistoryStep[]>([]);
  const [outcome, setOutcome] = useState<{ text: string; specialist?: boolean } | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.get<any[]>("/api/diagnostics/trees").then(setTrees).catch((e: any) => setErr(e.message));
  }, []);

  const startTree = async (id: string) => {
    setErr(null); setActive(null); setHistory([]); setOutcome(null);
    const p = ctx.vehicleId ? `?vehicle_id=${ctx.vehicleId}` : "";
    try {
      const t: any = await api.get(`/api/diagnostics/trees/${encodeURIComponent(id)}${p}`);
      setActive(t);
      setNodeId(t.start);
    } catch (e: any) { setErr(e.message); }
  };

  const pickOption = (opt: any, node: any) => {
    setHistory((h) => [...h, { nodeId, prompt: node.prompt, choice: opt.label }]);
    if (opt.next && active?.nodes?.[opt.next]) {
      const nextNode = active.nodes[opt.next];
      setNodeId(opt.next);
      if (nextNode.specialist_referral && nextNode.outcome) {
        setOutcome({ text: nextNode.outcome, specialist: true });
      }
    } else if (opt.outcome) {
      setOutcome({ text: opt.outcome, specialist: node.safety_level >= 4 });
    }
  };

  const saveToRepair = async () => {
    if (!active) return;
    setSaving(true); setErr(null);
    try {
      const rep: any = await api.post("/api/repairs", {
        title: `Guided triage: ${active.title}`.slice(0, 80),
        vehicle_id: ctx.vehicleId,
      });
      for (const h of history) {
        await api.post(`/api/repairs/${rep.id}/entries`, {
          kind: "note",
          text: `Check: ${h.prompt} -> Observed: ${h.choice}`,
        });
      }
      if (outcome) {
        await api.post(`/api/repairs/${rep.id}/entries`, {
          kind: "note",
          text: `Triage conclusion: ${outcome.text}`,
        });
      }
      ctx.go("repairs", String(rep.id));
    } catch (e: any) { setErr(e.message); }
    finally { setSaving(false); }
  };

  const curNode = active && nodeId ? active.nodes?.[nodeId] : null;

  return (
    <div className="card" style={{ marginTop: 14 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h2 style={{ margin: 0 }}>Guided diagnostic checklists</h2>
        {active && <button className="small" onClick={() => { setActive(null); setHistory([]); setOutcome(null); }}>All checklists</button>}
      </div>
      <p className="small muted">
        Deterministic, non-invasive-first troubleshooting trees (no AI required). High-voltage and refrigerant faults escalate to specialist referral.
      </p>
      <ErrorText error={err} />

      {!active ? (
        trees.length === 0 ? <Spinner label="Loading checklists…" /> : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: 10 }}>
            {trees.map((t) => (
              <div key={t.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                <b>{t.title}</b>
                <p className="small muted" style={{ margin: "6px 0 10px" }}>{t.summary}</p>
                <button className="small primary" onClick={() => startTree(t.id)}>Start checklist →</button>
              </div>
            ))}
          </div>
        )
      ) : (
        <div>
          <h3 style={{ marginTop: 6 }}>{active.title}</h3>
          {history.length > 0 && (
            <div className="small muted" style={{ marginBottom: 10 }}>
              {history.map((h, i) => (
                <div key={i}>✓ {h.choice}</div>
              ))}
            </div>
          )}

          {outcome ? (
            <div className={`banner ${outcome.specialist ? "l4" : "l2"}`} style={{ marginTop: 8 }}>
              <p style={{ marginTop: 0 }}><b>{outcome.specialist ? "Specialist referral (Level 4)" : "Recommended next step"}</b></p>
              <p>{outcome.text}</p>
              <div className="row" style={{ gap: 8, marginTop: 10 }}>
                <button className="small primary" disabled={saving} onClick={saveToRepair}>
                  {saving ? "Saving…" : "Save to Repair Project →"}
                </button>
                <button className="small" onClick={() => startTree(active.id)}>Restart</button>
              </div>
            </div>
          ) : curNode && (
            <div style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 12 }}>
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                <span className="pill">Risk level {curNode.safety_level}</span>
                {history.length > 0 && <button className="small" onClick={() => startTree(active.id)}>Restart</button>}
              </div>
              <p style={{ fontWeight: 600, margin: "6px 0 12px" }}>{curNode.prompt}</p>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {(curNode.options || []).map((opt: any, i: number) => (
                  <button key={i} className="small" style={{ textAlign: "left" }} onClick={() => pickOption(opt, curNode)}>
                    {opt.label}
                  </button>
                ))}
              </div>
              {curNode.procedures && curNode.procedures.length > 0 && (
                <div style={{ marginTop: 12, paddingTop: 8, borderTop: "1px solid var(--border)" }}>
                  <div className="small muted" style={{ marginBottom: 4 }}>Relevant procedures in your manuals:</div>
                  <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
                    {curNode.procedures.map((p: any) => (
                      <button key={p.document_id} className="small" onClick={() => ctx.go("manuals", encodeURIComponent(p.document_id))}>
                        {p.title} →
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
