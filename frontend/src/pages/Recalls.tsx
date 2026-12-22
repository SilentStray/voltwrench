import { useEffect, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import { ErrorText, Spinner } from "../components/common";

export default function Recalls({ ctx }: { ctx: Ctx }) {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api.get<any>(`/api/recalls${ctx.vehicleId ? `?vehicle_id=${ctx.vehicleId}` : ""}`).then(setD);
  useEffect(() => { load(); }, [ctx.vehicleId]);
  async function fetchNow() {
    setErr(null);
    if (!confirm(`This sends the make, model and model year (not your VIN) to NHTSA (api.nhtsa.gov). Continue?`)) return;
    setBusy(true);
    try { await api.post("/api/recalls/fetch", { vehicle_id: ctx.vehicleId }); await load(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }
  if (!d) return <Spinner />;
  return (
    <div>
      <h1>Recalls</h1>
      <div className="card">
        <p style={{ marginTop: 0 }}>U.S. safety recalls from NHTSA, stored on this computer for offline use. Confirm whether a recall applies to your specific VIN with the manufacturer or at nhtsa.gov/recalls.</p>
        {!ctx.vehicleId ? <p className="muted">Select a car with a model and model year.</p>
          : !d.online_enabled ? <p className="muted">Online lookups are off. Turn them on in Settings to download recalls.</p>
          : <button className="primary" onClick={fetchNow} disabled={busy || !d.model || !d.model_year}>{busy ? <Spinner label="Downloading…" /> : `Update recalls for ${d.model ?? "?"} ${d.model_year ?? "?"}`}</button>}
        {ctx.vehicleId && (!d.model || !d.model_year) && <p className="small" style={{ color: "var(--warn)" }}>The selected car needs a model and model year.</p>}
        <ErrorText error={err} />
      </div>
      {d.recalls.length === 0 ? <p className="muted">No recalls stored{ctx.vehicleId ? " for this car" : ""}.</p> :
        d.recalls.map((r: any) => (
          <div className="card" key={r.campaign + r.model + r.model_year}>
            <div className="row" style={{ justifyContent: "space-between" }}><b className="mono">{r.campaign}</b><span className="muted small">{r.report_date} · fetched {r.fetched_at}</span></div>
            <h3>{r.component}</h3>
            <p><b>Summary:</b> {r.summary}</p>
            {r.consequence && <p><b>Consequence:</b> {r.consequence}</p>}
            {r.remedy && <p><b>Remedy:</b> {r.remedy}</p>}
          </div>
        ))}
    </div>
  );
}
