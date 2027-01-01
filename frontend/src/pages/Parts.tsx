import { useEffect, useState } from "react";
import { api } from "../api";
import type { Ctx } from "../App";
import { ErrorText, Spinner } from "../components/common";

export default function Parts({ ctx }: { ctx: Ctx }) {
  const [kind, setKind] = useState<"part_number" | "tool_number">("part_number");
  const [revisionsOnly, setRevisionsOnly] = useState(false);
  const [q, setQ] = useState("");
  const [ov, setOv] = useState<any>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    setErr(null);
    const p = new URLSearchParams({ kind });
    if (ctx.vehicleId) p.set("vehicle_id", String(ctx.vehicleId));
    if (q.trim()) p.set("q", q.trim());
    if (revisionsOnly && kind === "part_number") p.set("revisions_only", "true");
    try { setOv(await api.get(`/api/parts/overview?${p}`)); } catch (e: any) { setErr(e.message); }
  };

  const loadDetail = async (code: string) => {
    setSelected(code); setDetail(null);
    const p = new URLSearchParams({ kind });
    if (ctx.vehicleId) p.set("vehicle_id", String(ctx.vehicleId));
    try { setDetail(await api.get(`/api/parts/detail/${encodeURIComponent(code)}?${p}`)); } catch (e: any) { setErr(e.message); }
  };

  useEffect(() => { load(); }, [ctx.vehicleId, kind, revisionsOnly]);
  useEffect(() => { if (selected) loadDetail(selected); }, [ctx.vehicleId]);

  return (
    <div>
      <h1>Parts &amp; special tools</h1>
      <p className="muted small">
        Part numbers and special service tools extracted from your imported manuals. Multi-revision families group
        observed revisions (e.g. <span className="mono">-A</span>, <span className="mono">-B</span>) sharing the same base part number; confirm fitment against the official EPC before ordering.
      </p>
      <ErrorText error={err} />

      <div className="row" style={{ gap: 8, marginBottom: 12, alignItems: "center" }}>
        <button className={`small ${kind === "part_number" ? "primary" : ""}`} onClick={() => { setKind("part_number"); setSelected(null); }}>
          Part numbers
        </button>
        <button className={`small ${kind === "tool_number" ? "primary" : ""}`} onClick={() => { setKind("tool_number"); setSelected(null); }}>
          Special service tools
        </button>
        {kind === "part_number" && (
          <label className="row small" style={{ marginLeft: 8, fontWeight: 400 }}>
            <input type="checkbox" checked={revisionsOnly} onChange={(e) => setRevisionsOnly(e.target.checked)} />
            Multi-revision families only {ov ? `(${ov.multi_revision_families})` : ""}
          </label>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: selected ? "1fr 1.2fr" : "1fr", gap: 14, alignItems: "start" }}>
        <div className="card">
          <div className="row" style={{ gap: 8, marginBottom: 10 }}>
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && load()}
              placeholder={kind === "part_number" ? "Search part number (e.g. 1135762-00-A) or procedure…" : "Search tool number or procedure…"} style={{ flex: 1 }} />
            <button className="small primary" onClick={load}>Search</button>
          </div>
          {!ov ? <Spinner label="Loading parts index…" /> : ov.items.length === 0 ? (
            <p className="muted small">No matching {kind === "part_number" ? "part numbers" : "special tools"} found for the selected car.</p>
          ) : (
            <table className="small">
              <thead><tr><th>Number</th><th>Procedures</th><th>Observed revisions</th><th>Sample procedures</th></tr></thead>
              <tbody>
                {ov.items.map((it: any) => (
                  <tr key={it.code} onClick={() => loadDetail(it.code)}
                    style={{ cursor: "pointer", background: selected === it.code ? "var(--bg)" : undefined }}>
                    <td className="mono"><b>{it.code}</b></td>
                    <td>{it.procedures_count}</td>
                    <td className="mono">{it.family_revisions.length > 1 ? <span className="pill ok">{it.family_revisions.length} revs</span> : "1"}</td>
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
                {detail.siblings.length > 1 && (
                  <div style={{ marginTop: 10 }}>
                    <div className="small muted" style={{ marginBottom: 4 }}>
                      Observed revisions in base family <span className="mono">{detail.base}</span>:
                    </div>
                    <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
                      {detail.siblings.map((s: any) => (
                        <button key={s.code} className={`small mono ${s.code === selected ? "primary" : ""}`} onClick={() => loadDetail(s.code)}>
                          {s.code} ({s.procedures_count})
                        </button>
                      ))}
                    </div>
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
