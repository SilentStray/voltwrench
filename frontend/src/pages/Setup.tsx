import { useEffect, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import { ErrorText, Spinner } from "../components/common";

function gb(bytes: number) { return (bytes / 2 ** 30).toFixed(bytes > 2 ** 30 ? 1 : 2) + " GB"; }

// First-run setup: local AI in the background + downloading the manuals to this computer.
export default function Setup({ ctx }: { ctx: Ctx }) {
  const [s, setS] = useState<any>(null);
  const [dl, setDl] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [terms, setTerms] = useState<any>(null);
  const [upd, setUpd] = useState<any>(null);
  const [updBusy, setUpdBusy] = useState<string | null>(null);

  const load = async () => {
    try { setS(await api.get("/api/setup")); setDl(await api.get("/api/downloads")); } catch (e: any) { setErr(e.message); }
  };
  useEffect(() => { load(); const t = setInterval(load, 2000); return () => clearInterval(t); }, []);
  if (!s) return <Spinner label="Checking this computer…" />;

  const pulling = (m: string) => s.pulls.find((p: any) => p.model === m && p.status === "running");
  const installed = (m: string) => s.installed_models.some((x: string) => x === m || x === `${m}:latest`);
  const act = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); await load(); } catch (e: any) { setErr(e.message); } };

  return (
    <div>
      <h1>Downloads & local AI</h1>
      <ErrorText error={err} />

      <div className="card">
        <h2 style={{ marginTop: 0 }}>1 · Local AI (runs on this computer)</h2>
        <p className="small muted">
          {s.hardware.gpus.length ? s.hardware.gpus.map((g: any) => `${g.name} (${g.vram_gb} GB)`).join(", ") : "No supported GPU detected"} ·
          RAM {s.hardware.ram_gb ?? "?"} GB · tier: <b>{s.hardware.tier?.label ?? "CPU only"}</b>
        </p>
        {!s.ollama.installed && (
          <div className="banner l3">
            <h3>The local AI engine (Ollama) is not installed</h3>
            <p>VoltWrench uses the free, open-source Ollama engine to run AI models privately on your computer.
              Install it from <a href={s.ollama.download_url} target="_blank" rel="noreferrer">{s.ollama.download_url}</a>, then come back here.
              Manuals, search and specifications work without it.</p>
          </div>
        )}
        {s.ollama.installed && !s.ollama.running && (
          <div className="row"><span className="pill warn">not running</span>
            <button onClick={() => act(() => api.post("/api/ai/start"))}>Start local AI</button></div>
        )}
        {s.ollama.running && (
          <>
            <p><span className="pill ok">running</span> {s.selected_model ? <>Answering with <b className="mono">{s.selected_model}</b></> : "No chat model installed yet."}</p>
            <h3>Recommended for your hardware: {s.recommended.label}</h3>
            <table><thead><tr><th>Model</th><th>Download</th><th>Licence</th><th></th></tr></thead><tbody>
              {s.recommended.models.map((m: any) => {
                const p = pulling(m.ollama);
                return (
                  <tr key={m.ollama}><td className="mono">{m.ollama}{m.note && <div className="small muted">{m.note}</div>}</td><td>{m.size_gb} GB</td><td>{m.license}</td>
                    <td>{installed(m.ollama) ? (s.selected_model === m.ollama ? <span className="pill ok">in use</span>
                      : <button className="small" onClick={() => act(() => api.post("/api/models/select", { name: m.ollama }))}>Use</button>)
                      : p ? <span className="small">{p.total ? `${Math.round((100 * p.completed) / p.total)}%` : p.message}</span>
                      : <button className="small primary" onClick={() => confirm(`Download ${m.ollama} (about ${m.size_gb} GB) from the Ollama model library?`) && act(() => api.post("/api/ai/pull", { model: m.ollama }))}>Download</button>}</td></tr>
                );
              })}
            </tbody></table>
            {s.chat_models.length > 0 && (
              <p className="small">Installed: {s.chat_models.map((m: string) => (
                <button key={m} className={`small ${m === s.selected_model ? "primary" : ""}`} style={{ margin: 3 }}
                  onClick={() => act(() => api.post("/api/models/select", { name: m }))}>{m}</button>))}</p>
            )}
            <p className="small">Search model (for finding related procedures): <b className="mono">{s.embed_model}</b>{" "}
              {s.embed_installed ? <span className="pill ok">installed</span>
                : pulling(s.embed_model) ? <Spinner label="downloading…" />
                : <button className="small" onClick={() => act(() => api.post("/api/ai/pull", { model: s.embed_model }))}>Download (≈0.3 GB)</button>}</p>
            <p className="small muted">Suggestions are starting points, not a ranking. Use the evaluation tool to compare models on your own documentation.</p>
          </>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>2 · Service manuals (downloaded to this computer)</h2>
        <p className="small muted">The manuals are not included with this program. Each one is downloaded from the manufacturer's public service website
          directly to this computer when you click Download, slowly (about one page per second) and never shared. Stored in <span className="mono">{s.data_dir}</span>.</p>
        <table><thead><tr><th>Manual</th><th>Status</th><th></th></tr></thead><tbody>
          {dl.map((d) => {
            const done = (d.pages.done || 0) + (d.pages.not_modified || 0);
            const total = d.active?.discovered || d.last_run?.discovered || 0;
            return (
              <tr key={d.id}>
                <td><b>{d.title}</b><div className="small muted">{d.publisher}</div></td>
                <td className="small">
                  {d.active ? <><Spinner /> {d.active.phase} — {d.active.done}/{d.active.discovered} pages{d.active.failed ? `, ${d.active.failed} failed` : ""}
                    <div className="muted">≈ {Math.max(0, Math.round((d.active.discovered - d.active.done) / 60))} min left</div></>
                    : total ? <>{done}/{total} pages · {gb(d.stored_bytes)}<div className="muted">{d.last_run?.status}: {d.last_run?.message}</div></>
                    : <span className="muted">not downloaded</span>}
                </td>
                <td>{d.active ? <button className="small" onClick={() => act(() => api.post(`/api/downloads/${d.id}/stop`))}>Pause</button>
                  : d.terms_acknowledged ? <button className="small primary" onClick={() => act(() => api.post(`/api/downloads/${d.id}/start`, {}))}>{total ? (done < total ? "Resume" : "Check for updates") : "Download"}</button>
                  : <button className="small primary" onClick={() => setTerms(d)}>Download…</button>}</td>
              </tr>
            );
          })}
        </tbody></table>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>3 · App updates (GitHub Releases)</h2>
        <p className="small muted">
          VoltWrench never checks for updates automatically. Click below to check GitHub Releases; standalone Windows
          updates are verified against their SHA-256 checksum before replacing <span className="mono">VoltWrench.exe</span> (your <span className="mono">data/</span> folder is never touched).
        </p>
        <div className="row" style={{ alignItems: "center", gap: 10 }}>
          <button className="small" disabled={!!updBusy} onClick={async () => {
            setErr(null); setUpdBusy("Checking GitHub Releases…");
            try { setUpd(await api.get("/api/updates/check")); } catch (e: any) { setErr(e.message); }
            finally { setUpdBusy(null); }
          }}>Check for updates</button>
          {updBusy && <Spinner label={updBusy} />}
          {upd && !updBusy && (
            upd.update_available
              ? <span className="pill warn">Update available: v{upd.latest_version} (installed: v{upd.current_version})</span>
              : <span className="pill ok">Up to date (v{upd.current_version})</span>
          )}
        </div>
        {upd?.update_available && (
          <div style={{ marginTop: 10 }}>
            {upd.release_notes && <pre className="small" style={{ whiteSpace: "pre-wrap", maxHeight: 160, overflow: "auto", background: "var(--bg)", padding: 8, borderRadius: 6 }}>{upd.release_notes}</pre>}
            <div className="row" style={{ marginTop: 8, gap: 8 }}>
              {upd.can_self_update ? (
                <button className="primary small" disabled={!!updBusy} onClick={async () => {
                  if (!confirm(`Download, SHA-256 verify, and install VoltWrench v${upd.latest_version}? The app will restart automatically.`)) return;
                  setErr(null); setUpdBusy(`Downloading & verifying v${upd.latest_version}…`);
                  try {
                    const r: any = await api.post("/api/updates/install", {});
                    if (r.status === "restarting") setUpdBusy(`Verified! Restarting into v${r.version}…`);
                    else { setUpdBusy(null); setUpd({ ...upd, update_available: false }); }
                  } catch (e: any) { setErr(e.message); setUpdBusy(null); }
                }}>Download &amp; Install v{upd.latest_version}</button>
              ) : (
                <a className="small" href={upd.release_url} target="_blank" rel="noreferrer">Open GitHub Release v{upd.latest_version} ↗</a>
              )}
              <a className="small muted" href={upd.release_url} target="_blank" rel="noreferrer">Release notes ↗</a>
            </div>
          </div>
        )}
      </div>

      {terms && (
        <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && setTerms(null)}><div className="card modal" role="dialog" aria-modal="true" aria-labelledby="terms-h">
          <h2 id="terms-h" style={{ marginTop: 0 }}>Before downloading: {terms.title}</h2>
          <p><b>Publisher:</b> {terms.publisher} · <b>Licence:</b> {terms.license}</p>
          <p>{terms.terms_summary}</p>
          <p>Read the publisher's terms: <a href={terms.terms_url} target="_blank" rel="noreferrer">{terms.terms_url}</a></p>
          <ul>
            <li>You decide whether downloading for your own repair research is appropriate where you live.</li>
            <li>The download is for use on this computer only. Do not share or republish the downloaded manuals.</li>
            <li>VoltWrench stops immediately if the website restricts access; it never logs in or bypasses protections.</li>
          </ul>
          <div className="row">
            <button className="primary" onClick={() => act(async () => { await api.post(`/api/downloads/${terms.id}/acknowledge`); await api.post(`/api/downloads/${terms.id}/start`, {}); setTerms(null); })}>
              I have read the terms — download</button>
            <button onClick={() => setTerms(null)}>Cancel</button>
          </div>
        </div></div>
      )}

      <div className="row"><button className="primary" onClick={() => ctx.go("diagnose")}>Continue to diagnosing →</button></div>
    </div>
  );
}
