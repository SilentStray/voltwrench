import { useEffect, useState } from "react";
import { api } from "../api";
import { ErrorText, Spinner } from "../components/common";

export default function Settings() {
  const [h, setH] = useState<any>(null);
  const [s, setS] = useState<any>(null);
  const [upd, setUpd] = useState<any>(null);
  const [updBusy, setUpdBusy] = useState<string | null>(null);
  const [updErr, setUpdErr] = useState<string | null>(null);
  const [inst, setInst] = useState<any>(null);
  const [instBusy, setInstBusy] = useState<boolean>(false);
  const load = () => {
    api.get("/api/health").then(setH);
    api.get("/api/setup").then(setS);
    api.get("/api/install/status").then(setInst).catch(() => {});
  };
  useEffect(load, []);
  if (!h || !s) return null;
  return (
    <div>
      <h1>Settings</h1>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Updates</h2>
        <p className="small muted">
          Installed version: <b className="mono">v{h.version}</b>. VoltWrench never checks for updates automatically.
          Click below to check GitHub Releases; standalone Windows updates are verified against their SHA-256 checksum
          before replacing <span className="mono">VoltWrench.exe</span> (your <span className="mono">data/</span> folder is never touched).
        </p>
        <ErrorText error={updErr} />
        <div className="row" style={{ alignItems: "center", gap: 10 }}>
          <button className="small" disabled={!!updBusy} onClick={async () => {
            setUpdErr(null); setUpdBusy("Checking GitHub Releases…");
            try { setUpd(await api.get("/api/updates/check")); } catch (e: any) { setUpdErr(e.message); }
            finally { setUpdBusy(null); }
          }}>Check for updates</button>
          {updBusy && <Spinner label={updBusy} />}
          {upd && !updBusy && (
            upd.update_available
              ? <span className="pill warn">Update available: v{upd.latest_version}</span>
              : <span className="pill ok">Up to date (v{upd.current_version})</span>
          )}
        </div>
        {upd?.update_available && (
          <div style={{ marginTop: 10 }}>
            {upd.release_notes && (
              <pre className="small" style={{ whiteSpace: "pre-wrap", maxHeight: 160, overflow: "auto", background: "var(--bg)", padding: 8, borderRadius: 6 }}>
                {upd.release_notes}
              </pre>
            )}
            <div className="row" style={{ marginTop: 8, gap: 8 }}>
              {upd.can_self_update ? (
                <button className="primary small" disabled={!!updBusy} onClick={async () => {
                  if (!confirm(`Download, SHA-256 verify, and install VoltWrench v${upd.latest_version}? The app will restart automatically.`)) return;
                  setUpdErr(null); setUpdBusy(`Downloading & verifying v${upd.latest_version}…`);
                  try {
                    const r: any = await api.post("/api/updates/install", {});
                    if (r.status === "restarting") setUpdBusy(`Verified! Restarting into v${r.version}…`);
                    else { setUpdBusy(null); setUpd({ ...upd, update_available: false }); }
                  } catch (e: any) { setUpdErr(e.message); setUpdBusy(null); }
                }}>Download &amp; Install v{upd.latest_version}</button>
              ) : (
                <a className="small" href={upd.release_url} target="_blank" rel="noreferrer">Open GitHub Release v{upd.latest_version} ↗</a>
              )}
              <a className="small muted" href={upd.release_url} target="_blank" rel="noreferrer">Release notes ↗</a>
            </div>
          </div>
        )}
      </div>
      {inst?.supported && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Windows installation</h2>
          <p className="small muted">
            Install <span className="mono">VoltWrench.exe</span> to <span className="mono">{inst.install_path}</span>,
            add a Start Menu shortcut, and register it in Windows <b>Settings → Apps → Installed apps</b> (per-user, no admin required).
            Uninstalling removes the app and shortcut while preserving your <span className="mono">data/</span> folder.
          </p>
          <div className="row" style={{ alignItems: "center", gap: 10 }}>
            {inst.installed ? (
              <>
                <span className="pill ok">Installed (v{inst.registered_version})</span>
                <button className="small" disabled={instBusy} onClick={async () => {
                  setInstBusy(true); setUpdErr(null);
                  try { setInst(await api.post("/api/install", {})); } catch (e: any) { setUpdErr(e.message); }
                  finally { setInstBusy(false); }
                }}>Repair / Refresh shortcut</button>
                <button className="small" disabled={instBusy} onClick={async () => {
                  if (!confirm("Uninstall VoltWrench from Windows Installed Apps and Start Menu? Your data/ folder will be kept.")) return;
                  setInstBusy(true); setUpdErr(null);
                  try { setInst(await api.post("/api/uninstall", {})); } catch (e: any) { setUpdErr(e.message); }
                  finally { setInstBusy(false); }
                }}>Uninstall</button>
              </>
            ) : (
              <button className="primary small" disabled={instBusy} onClick={async () => {
                setInstBusy(true); setUpdErr(null);
                try { setInst(await api.post("/api/install", {})); } catch (e: any) { setUpdErr(e.message); }
                finally { setInstBusy(false); }
              }}>Install to Start Menu &amp; Windows Apps</button>
            )}
          </div>
        </div>
      )}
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
        VoltWrench is an independent open-source project. It is not affiliated with, endorsed by, or sponsored by Tesla, Inc.
        Vehicle and manual names identify the vehicles the documentation is for. Repairs are your responsibility: follow the manufacturer's
        procedures and warnings, and use a qualified professional for high-voltage, airbag, braking, steering or structural work.
      </div>
    </div>
  );
}
