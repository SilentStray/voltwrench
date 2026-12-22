import { useEffect, useState } from "react";
import { api, MODEL_NAMES, waitTask } from "../api";
import { ErrorText, Spinner } from "../components/common";

// Knowledge-base dashboard: coverage matrix, sources & permissions, manual import, jobs and failures.
export default function Knowledge() {
  const [st, setSt] = useState<any>(null);
  const [sources, setSources] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [src, setSrc] = useState("user-documents");
  const [attest, setAttest] = useState(false);
  const [models, setModels] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [path, setPath] = useState("");
  const [task, setTask] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    setSt(await api.get("/api/kb/stats")); setSources(await api.get("/api/sources")); setJobs(await api.get("/api/kb/jobs"));
  };
  useEffect(() => { load(); }, []);

  async function run(p: Promise<any>) {
    setErr(null);
    try { const { task: id } = await p; const t = await waitTask(id, setTask); setTask(t); await load(); }
    catch (e: any) { setErr(e.message); }
  }
  const attestation = attest ? "I am authorized to possess and process this material for my own repair research." : "";
  function upload() {
    if (!files?.length) return;
    const fd = new FormData();
    fd.append("source_id", src); fd.append("attestation", attestation); fd.append("models", models);
    for (const f of Array.from(files)) fd.append("files", f);
    run(api.post("/api/kb/upload", fd));
  }

  if (!st) return <Spinner />;
  const selected = sources.find((s) => s.id === src);
  return (
    <div>
      <h1>Knowledge base</h1>
      <div className="card">
        <div className="row">
          <span><b>{st.documents}</b> documents</span><span><b>{st.chunks}</b> sections</span><span><b>{st.specs}</b> specifications</span>
          <span><b>{st.embedded_chunks}</b>/{st.chunks} in semantic index</span><span><b>{st.superseded_revisions}</b> older revisions kept</span>
          {st.embedded_chunks < st.chunks && <button className="small" onClick={() => run(api.post("/api/kb/embed"))}>Build semantic index</button>}
        </div>
        {task && <p className="small">{task.kind}: {task.status} {task.progress ? `(${task.progress})` : ""} {typeof task.result === "string" ? task.result : task.result ? JSON.stringify(task.result) : ""}</p>}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Coverage</h2>
        <p className="small muted">Documents available on this computer per vehicle generation. Zero means the app cannot answer for that vehicle and will say so.</p>
        <div style={{ overflowX: "auto" }}>
          <table className="matrix"><thead><tr><th>Vehicle</th>{st.doc_types.map((t: string) => <th key={t}>{t.replace(/_/g, " ")}</th>)}<th>Total</th></tr></thead><tbody>
            {st.coverage.map((c: any) => (
              <tr key={c.model + c.generation}><td>{MODEL_NAMES[c.model] ?? c.model}{c.generation ? ` — ${c.label}` : ""}</td>
                {st.doc_types.map((t: string) => <td key={t} className={c.counts[t] ? "" : "zero"}>{c.counts[t] || "·"}</td>)}
                <td><b>{c.total}</b></td></tr>
            ))}</tbody></table>
        </div>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Import your own documents</h2>
        <p className="small muted">HTML, PDF, text or Markdown that you are authorized to possess (e.g. manuals you own, your own notes). Community material is labelled separately from official procedures.</p>
        <div className="grid2">
          <div><label>Source</label>
            <select value={src} onChange={(e) => setSrc(e.target.value)}>{sources.filter((s) => s.permissions.local_indexing !== "not_permitted").map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}</select></div>
          <div><label>Applies to models <span className="hint">comma-separated ids, optional</span></label>
            <input value={models} onChange={(e) => setModels(e.target.value)} placeholder="e.g. model_3" /></div>
        </div>
        {selected && <p className="small muted">{selected.terms_summary}</p>}
        <label>Files</label><input type="file" multiple accept=".html,.htm,.pdf,.txt,.md" onChange={(e) => setFiles(e.target.files)} />
        <label>…or a folder on this computer</label><input value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\\Manuals\\MyCar" />
        <label className="row" style={{ fontWeight: 400 }}><input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={attest} onChange={(e) => setAttest(e.target.checked)} />
          I am authorized to possess and process this material for my own repair research.</label>
        <ErrorText error={err} />
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" disabled={!attest || !files?.length} onClick={upload}>Import files</button>
          <button disabled={!attest || !path} onClick={() => run(api.post("/api/kb/import", { path, source_id: src, attestation, models: models.split(",").map((m) => m.trim()).filter(Boolean) }))}>Import folder</button>
        </div>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Sources and permissions</h2>
        <table className="small"><thead><tr><th>Source</th><th>Authority</th><th>Download</th><th>Local use</th><th>Redistribution</th><th>Verified</th></tr></thead><tbody>
          {sources.map((s) => <tr key={s.id}><td>{s.title}<div className="muted">{s.license}</div></td><td>{s.authority}</td>
            <td>{s.permissions.automated_retrieval}</td><td>{s.permissions.local_indexing}</td><td>{s.permissions.redistribution}</td><td>{s.last_verified ?? "—"}</td></tr>)}
        </tbody></table>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Import jobs</h2>
        <table className="small"><thead><tr><th>#</th><th>Source</th><th>Status</th><th>New</th><th>Updated</th><th>Unchanged</th><th>Failed</th><th>Started</th><th></th></tr></thead><tbody>
          {jobs.slice(0, 15).map((j) => <tr key={j.id}><td>{j.id}</td><td>{j.source_id}</td><td>{j.status}</td><td>{j.imported}</td><td>{j.updated}</td><td>{j.unchanged}</td><td>{j.failed}</td><td>{j.started_at}</td>
            <td>{j.status === "interrupted" && <button className="small" onClick={() => run(api.post(`/api/kb/jobs/${j.id}/resume`))}>Resume</button>}</td></tr>)}
        </tbody></table>
        {st.failed_imports.length > 0 && <details><summary>{st.failed_imports.length} failed file(s)</summary>
          <ul className="small">{st.failed_imports.map((f: any, i: number) => <li key={i}><span className="mono">{f.path}</span> — {f.detail}</li>)}</ul></details>}
      </div>
    </div>
  );
}
