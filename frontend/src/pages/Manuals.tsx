import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import DocPanel from "../components/DocPanel";
import { ApplicabilityPill, Spinner } from "../components/common";

// Browse and search the imported manuals without any AI involvement.
export default function Manuals({ ctx, docId }: { ctx: Ctx; docId: string | null }) {
  const [docs, setDocs] = useState<any[] | null>(null);
  const [filter, setFilter] = useState("");
  const [q, setQ] = useState("");
  const [res, setRes] = useState<any>(null);
  const [chunk, setChunk] = useState<number | null>(null);
  const vehicle = ctx.vehicles.find((v) => v.id === ctx.vehicleId);
  const model = vehicle?.attributes.model?.value ?? "";

  useEffect(() => { api.get<any[]>(`/api/documents?limit=1000${model ? `&model=${model}` : ""}`).then(setDocs); }, [model]);
  const tree = useMemo(() => {
    const t: Record<string, any[]> = {};
    for (const d of docs ?? []) {
      if (filter && !d.title.toLowerCase().includes(filter.toLowerCase()) && d.procedure_id !== filter) continue;
      const k = `${d.source_id} › ${d.section_path.join(" › ") || "General"}`;
      (t[k] ||= []).push(d);
    }
    return t;
  }, [docs, filter]);

  async function search() {
    if (!q.trim()) return;
    setRes(await api.get(`/api/search?q=${encodeURIComponent(q)}${ctx.vehicleId ? `&vehicle_id=${ctx.vehicleId}` : ""}`));
  }
  const openDoc = (id: string, c?: number) => { setChunk(c ?? null); ctx.go("manuals", encodeURIComponent(id)); };

  return (
    <div>
      <h1>Service manuals</h1>
      <div className="split">
        <div>
          <div className="card">
            <label htmlFor="s" style={{ marginTop: 0 }}>Search <span className="hint">keywords, correction codes, part numbers — no AI</span></label>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input id="s" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} placeholder="e.g. caliper, 33030102" />
              <button className="primary" onClick={search}>Search</button>
            </div>
            {res && (
              <div style={{ marginTop: 10 }}>
                {res.results.length === 0 && <p className="muted">No matching sections{vehicle ? " for this car" : ""}.</p>}
                {res.results.map((x: any) => (
                  <div key={x.chunk_id} className="stmt">
                    <a href="#" onClick={(e) => { e.preventDefault(); openDoc(x.document.id, x.chunk_id); }}><b>{x.document.title}</b></a> — {x.heading}
                    <div className="row small"><ApplicabilityPill a={x.applicability} />{x.document.procedure_id && <span className="mono muted">{x.document.procedure_id}</span>}</div>
                  </div>
                ))}
                {res.excluded_not_applicable.length > 0 && <p className="small muted">{res.excluded_not_applicable.length} result(s) hidden: not for your car.</p>}
              </div>
            )}
          </div>
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}>Browse {model ? `(${model})` : "(all)"}</h3>
              <input style={{ maxWidth: 260 }} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter titles" aria-label="Filter titles" />
            </div>
            {!docs ? <Spinner /> : docs.length === 0 ? <p className="muted">No manuals imported{model ? " for this model" : ""}. Use “Downloads & local AI”.</p> :
              Object.entries(tree).map(([sec, ds]) => (
                <details key={sec} open={!!filter}>
                  <summary>{sec} <span className="muted small">({ds.length})</span></summary>
                  <ul>{ds.map((d) => <li key={d.id}><a href="#" onClick={(e) => { e.preventDefault(); openDoc(d.id); }}>{d.title}</a>
                    {d.procedure_id && <span className="mono muted small"> {d.procedure_id}</span>}</li>)}</ul>
                </details>
              ))}
          </div>
        </div>
        <div className="sticky">
          {docId ? <DocPanel docId={docId} chunkId={chunk} vehicleId={ctx.vehicleId} onOpen={(d) => openDoc(d)} />
            : <div className="card muted">Select a procedure to read it here.</div>}
        </div>
      </div>
    </div>
  );
}
