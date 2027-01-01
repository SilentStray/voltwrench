import { useEffect, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import { ErrorText, Spinner } from "../components/common";

export default function Alerts({ ctx }: { ctx: Ctx }) {
  const [q, setQ] = useState("");
  const [data, setData] = useState<any>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    setErr(null);
    const p = new URLSearchParams();
    if (ctx.vehicleId) p.set("vehicle_id", String(ctx.vehicleId));
    if (q.trim()) p.set("q", q.trim());
    try { setData(await api.get(`/api/alerts/overview?${p}`)); } catch (e: any) { setErr(e.message); }
  };

  const loadDetail = async (code: string) => {
    setSelected(code); setDetail(null);
    const p = new URLSearchParams();
    if (ctx.vehicleId) p.set("vehicle_id", String(ctx.vehicleId));
    try { setDetail(await api.get(`/api/alerts/detail/${encodeURIComponent(code)}?${p}`)); } catch (e: any) { setErr(e.message); }
  };

  useEffect(() => { load(); }, [ctx.vehicleId]);
  useEffect(() => { if (selected) loadDetail(selected); }, [ctx.vehicleId]);

  return (
    <div>
      <h1>Alerts &amp; bulletins</h1>
      <p className="muted small">
        Service Mode alert codes, DTCs, and imported service bulletins indexed locally. Import additional bulletins or
        Service Mode notes from the <b>Knowledge base</b> page to expand this catalogue.
      </p>
      <ErrorText error={err} />

      <div style={{ display: "grid", gridTemplateColumns: selected ? "1fr 1.2fr" : "1fr", gap: 14, alignItems: "start" }}>
        <div>
          <div className="card">
            <h2 style={{ marginTop: 0 }}>Service Mode alerts &amp; DTCs {data ? `(${data.total_alerts})` : ""}</h2>
            <div className="row" style={{ gap: 8, marginBottom: 10 }}>
              <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && load()}
                placeholder="Filter by alert code (e.g. BMS_a123) or title…" style={{ flex: 1 }} />
              <button className="small primary" onClick={load}>Search</button>
            </div>
            {!data ? <Spinner label="Loading alerts…" /> : data.alerts.length === 0 ? (
              <p className="muted small">No alert codes or DTCs indexed for the selected car.</p>
            ) : (
              <table className="small">
                <thead><tr><th>Code</th><th>Type</th><th>Procedures</th><th>Sample procedures</th></tr></thead>
                <tbody>
                  {data.alerts.map((a: any) => (
                    <tr key={`${a.kind}-${a.code}`} onClick={() => loadDetail(a.code)}
                      style={{ cursor: "pointer", background: selected === a.code ? "var(--bg)" : undefined }}>
                      <td className="mono">
                        <b>{a.code}</b>{" "}
                        {a.specialist && <span className="pill warn">HV/L4</span>}
                      </td>
                      <td>{a.kind}</td>
                      <td>{a.procedures_count}</td>
                      <td className="muted">{a.sample_titles.slice(0, 2).join(" · ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {data && data.bulletins.length > 0 && (
            <div className="card" style={{ marginTop: 14 }}>
              <h2 style={{ marginTop: 0 }}>Imported service bulletins ({data.bulletins.length})</h2>
              <table className="small">
                <thead><tr><th>Title</th><th>Date</th><th></th></tr></thead>
                <tbody>
                  {data.bulletins.map((b: any) => (
                    <tr key={b.document_id}>
                      <td><b>{b.title}</b></td>
                      <td className="muted">{b.publication_date || b.revision || "—"}</td>
                      <td><button className="small" onClick={() => ctx.go("manuals", encodeURIComponent(b.document_id))}>Open →</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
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
                    <b>High-voltage / specialist alert:</b> Follow the cited manufacturer isolation and diagnostic procedure with required training and PPE.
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
    </div>
  );
}
