import { useEffect, useState } from "react";
import { api } from "../api";

export default function Settings() {
  const [h, setH] = useState<any>(null);
  const [s, setS] = useState<any>(null);
  const load = () => { api.get("/api/health").then(setH); api.get("/api/setup").then(setS); };
  useEffect(load, []);
  if (!h || !s) return null;
  return (
    <div>
      <h1>Settings</h1>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Privacy</h2>
        <p>Your cars, VINs, repair logs and questions never leave this computer. The AI runs locally.</p>
        <label className="row" style={{ fontWeight: 400 }}>
          <input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={h.online_enabled}
            onChange={async (e) => { await api.post("/api/settings/online", { enabled: e.target.checked }); load(); }} />
          Allow optional online lookups (NHTSA recalls by make/model/year; VIN check sends the VIN to NHTSA — always asked first)
        </label>
        <p className="small muted">Manual downloads are separate: they only contact the manufacturer's public service site, only when you click Download.</p>
      </div>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>About this installation</h2>
        <table className="small"><tbody>
          <tr><th>Version</th><td>{h.version}</td></tr>
          <tr><th>Data folder</th><td className="mono">{s.data_dir}</td></tr>
          <tr><th>AI engine</th><td>{h.llm.backend} at {h.llm.url} — {h.llm.reachable ? "running" : "not running"}</td></tr>
          <tr><th>Answer model</th><td className="mono">{h.llm.model ?? "none"}</td></tr>
          <tr><th>Search model</th><td className="mono">{h.embed_model}</td></tr>
          <tr><th>Network exposure</th><td>{h.lan_exposed ? "LAN (token required)" : "this computer only (127.0.0.1)"}</td></tr>
        </tbody></table>
      </div>
      <div className="card small muted">
        OpenEV Workshop is an independent open-source project. It is not affiliated with, endorsed by, or sponsored by Tesla, Inc.
        Vehicle and manual names identify the vehicles the documentation is for. Repairs are your responsibility: follow the manufacturer's
        procedures and warnings, and use a qualified professional for high-voltage, airbag, braking, steering or structural work.
      </div>
    </div>
  );
}
