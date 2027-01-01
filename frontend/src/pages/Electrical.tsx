import { useEffect, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import { ErrorText, Spinner } from "../components/common";

export default function Electrical({ ctx }: { ctx: Ctx }) {
  const [tab, setTab] = useState<"connectors" | "specs">("connectors");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [overview, setOverview] = useState<any>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [specs, setSpecs] = useState<any[]>([]);
  const [specKind, setSpecKind] = useState("");
  const [specQ, setSpecQ] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const loadOverview = async () => {
    setErr(null);
    const params = new URLSearchParams();
    if (ctx.vehicleId) params.set("vehicle_id", String(ctx.vehicleId));
    if (q.trim()) params.set("q", q.trim());
    if (kind) params.set("kind", kind);
    try {
      setOverview(await api.get(`/api/electrical/overview?${params}`));
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const loadDetail = async (code: string) => {
    setSelected(code);
    setDetail(null);
    const params = new URLSearchParams();
    if (ctx.vehicleId) params.set("vehicle_id", String(ctx.vehicleId));
    try {
      setDetail(await api.get(`/api/electrical/detail/${encodeURIComponent(code)}?${params}`));
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const loadSpecs = async () => {
    setErr(null);
    const params = new URLSearchParams();
    if (ctx.vehicleId) params.set("vehicle_id", String(ctx.vehicleId));
    if (specKind) params.set("kind", specKind);
    if (specQ.trim()) params.set("q", specQ.trim());
    try {
      setSpecs(await api.get(`/api/electrical/specs?${params}`));
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => { loadOverview(); }, [ctx.vehicleId, kind]);
  useEffect(() => { if (selected) loadDetail(selected); }, [ctx.vehicleId]);
  useEffect(() => { if (tab === "specs") loadSpecs(); }, [tab, ctx.vehicleId, specKind]);

  return (
    <div>
      <h1>Electrical &amp; wiring</h1>
      <p className="muted small">
        Deterministic connector, ground, fuse, and electrical specification lookup across your imported manuals.
        High-voltage circuits are flagged for specialist training and PPE.
      </p>
      <ErrorText error={err} />

      <div className="row" style={{ gap: 8, marginBottom: 12 }}>
        <button className={`small ${tab === "connectors" ? "primary" : ""}`} onClick={() => setTab("connectors")}>
          Connectors, grounds &amp; fuses {overview ? `(${overview.total_items})` : ""}
        </button>
        <button className={`small ${tab === "specs" ? "primary" : ""}`} onClick={() => setTab("specs")}>
          Voltage, current &amp; resistance {overview ? `(${(overview.counts.voltage || 0) + (overview.counts.current || 0) + (overview.counts.resistance || 0)})` : ""}
        </button>
      </div>

      {tab === "connectors" && (
        <div style={{ display: "grid", gridTemplateColumns: selected ? "1fr 1.2fr" : "1fr", gap: 14, alignItems: "start" }}>
          <div className="card">
            <div className="row" style={{ gap: 8, marginBottom: 10 }}>
              <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && loadOverview()}
                placeholder="Filter by code (e.g. X909, X050, G101) or procedure…" style={{ flex: 1 }} />
              <select value={kind} onChange={(e) => setKind(e.target.value)} style={{ width: 150 }}>
                <option value="">All types</option>
                <option value="connector">Connectors (X…)</option>
                <option value="ground">Grounds (G…)</option>
                <option value="fuse">Fuses (F…)</option>
              </select>
              <button className="small primary" onClick={loadOverview}>Search</button>
            </div>
            {!overview ? <Spinner label="Loading electrical index…" /> : overview.items.length === 0 ? (
              <p className="muted small">No matching connectors, grounds, or fuses found for the selected car.</p>
            ) : (
              <table className="small">
                <thead><tr><th>Code</th><th>Type</th><th>Procedures</th><th>Sample procedures</th></tr></thead>
                <tbody>
                  {overview.items.map((it: any) => (
                    <tr key={`${it.kind}-${it.code}`} onClick={() => loadDetail(it.code)}
                      style={{ cursor: "pointer", background: selected === it.code ? "var(--bg)" : undefined }}>
                      <td className="mono">
                        <b>{it.code}</b>{" "}
                        {it.specialist && <span className="pill warn" title="High-voltage / specialist procedure">HV/L4</span>}
                      </td>
                      <td>{it.kind}</td>
                      <td>{it.procedures_count}</td>
                      <td className="muted">{it.sample_titles.slice(0, 2).join(" · ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {selected && (
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <h2 style={{ margin: 0 }} className="mono">{selected}</h2>
                <button className="small" onClick={() => { setSelected(null); setDetail(null); }}>Close</button>
              </div>
              {!detail ? <Spinner label={`Loading ${selected}…`} /> : (
                <>
                  {detail.specialist && (
                    <div className="banner l4" style={{ marginTop: 10 }}>
                      <b>High-voltage / specialist circuit:</b> Follow the manufacturer isolation procedure in full with required training and PPE.
                    </div>
                  )}
                  {detail.related_codes.length > 0 && (
                    <div style={{ marginTop: 10 }}>
                      <div className="small muted" style={{ marginBottom: 4 }}>Co-occurring connectors / grounds / fuses in these procedures:</div>
                      <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
                        {detail.related_codes.map((rc: any) => (
                          <button key={`${rc.kind}-${rc.code}`} className="small mono" onClick={() => loadDetail(rc.code)}>
                            {rc.code} ({rc.shared_procedures})
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                  {detail.specs.length > 0 && (
                    <div style={{ marginTop: 12 }}>
                      <h3 style={{ marginBottom: 6 }}>Electrical values in linked procedures</h3>
                      <table className="small">
                        <thead><tr><th>Value</th><th>Type</th><th>Context</th></tr></thead>
                        <tbody>
                          {detail.specs.slice(0, 12).map((sp: any, i: number) => (
                            <tr key={i}><td className="mono"><b>{sp.value_text}</b></td><td>{sp.kind}</td><td className="muted">{sp.context}</td></tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  <h3 style={{ marginTop: 14, marginBottom: 6 }}>Referenced procedures ({detail.procedures.length})</h3>
                  {detail.procedures.map((p: any, i: number) => (
                    <div key={i} style={{ borderTop: "1px solid var(--border)", paddingTop: 8, marginTop: 8 }}>
                      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                        <b>{p.title}</b>
                        <button className="small" onClick={() => ctx.go("manuals", encodeURIComponent(p.document_id))}>Open manual →</button>
                      </div>
                      <div className="small muted">{p.heading}{p.procedure_id ? ` · ${p.procedure_id}` : ""}</div>
                      {p.warnings.map((w: any, wi: number) => (
                        <div key={wi} className="banner l3 small" style={{ marginTop: 6 }}><b>{w.level.toUpperCase()}:</b> {w.text}</div>
                      ))}
                      <p className="small" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>{p.snippet}</p>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "specs" && (
        <div className="card">
          <div className="row" style={{ gap: 8, marginBottom: 10 }}>
            <input value={specQ} onChange={(e) => setSpecQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && loadSpecs()}
              placeholder="Search voltage, current, resistance (e.g. battery, heater, ohm, 12V)…" style={{ flex: 1 }} />
            <select value={specKind} onChange={(e) => setSpecKind(e.target.value)} style={{ width: 150 }}>
              <option value="">All electrical</option>
              <option value="voltage">Voltage</option>
              <option value="current">Current</option>
              <option value="resistance">Resistance</option>
            </select>
            <button className="small primary" onClick={loadSpecs}>Search</button>
          </div>
          {specs.length === 0 ? (
            <p className="muted small">No matching electrical specifications found.</p>
          ) : (
            <table className="small">
              <thead><tr><th>Value</th><th>Type</th><th>Procedure</th><th>Context</th></tr></thead>
              <tbody>
                {specs.map((sp: any) => (
                  <tr key={sp.id}>
                    <td className="mono"><b>{sp.value_text}</b> {sp.specialist && <span className="pill warn">HV/L4</span>}</td>
                    <td>{sp.kind}</td>
                    <td>
                      <button className="small" onClick={() => ctx.go("manuals", encodeURIComponent(sp.document_id))}>{sp.title}</button>
                    </td>
                    <td className="muted">{sp.context}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
