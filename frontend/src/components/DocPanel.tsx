import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { ApplicabilityPill, AuthorityPill, ErrorText, Spinner } from "./common";

// Split-pane document viewer. Shows the stored, structured text of a manufacturer document with the cited
// section highlighted, its provenance, extracted specifications, revisions and cross-references.
export default function DocPanel({ docId, chunkId, vehicleId, onOpen, onClose }: {
  docId: string; chunkId?: number | null; vehicleId?: number | null; onOpen?: (docId: string) => void; onClose?: () => void;
}) {
  const [doc, setDoc] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [raw, setRaw] = useState(false);
  const hl = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setDoc(null); setErr(null); setRaw(false);
    api.get<any>(`/api/documents/${encodeURIComponent(docId)}${vehicleId ? `?vehicle_id=${vehicleId}` : ""}`)
      .then(setDoc).catch((e) => setErr(String(e.message)));
  }, [docId, vehicleId]);
  useEffect(() => { hl.current?.scrollIntoView({ block: "start", behavior: "smooth" }); }, [doc, chunkId]);

  if (err) return <div className="card"><ErrorText error={err} /></div>;
  if (!doc) return <div className="card"><Spinner label="Loading document…" /></div>;
  return (
    <div className="card" aria-label="Document viewer">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="row"><AuthorityPill authority={doc.authority} />{doc.applicability && <ApplicabilityPill a={doc.applicability} />}
          {doc.status !== "active" && <span className="pill warn">superseded revision</span>}</div>
        {onClose && <button className="small" onClick={onClose} aria-label="Close document">Close</button>}
      </div>
      <h2 style={{ marginTop: 10 }}>{doc.title}</h2>
      <table className="small">
        <tbody>
          {doc.procedure_id && <tr><th>Correction code</th><td className="mono">{doc.procedure_id}</td></tr>}
          <tr><th>Section</th><td>{doc.section_path.join(" › ") || "—"}</td></tr>
          <tr><th>Publisher</th><td>{doc.publisher}</td></tr>
          <tr><th>Revision / date</th><td>{doc.revision || "not stated"}</td></tr>
          <tr><th>Applies to</th><td>{doc.models.join(", ") || "not declared"}{doc.generations.length ? ` — generation ${doc.generations.join(", ")}` : " — all variants (not restricted in title)"}{doc.drive_side ? ` — ${doc.drive_side} only` : ""}</td></tr>
          {(doc.region || doc.config_labels?.length > 0) && <tr><th>Specific to</th><td>{[doc.region, ...(doc.config_labels || [])].filter(Boolean).join(" · ")}</td></tr>}
          {doc.applicability && <tr><th>Your vehicle</th><td>{doc.applicability.explanation}</td></tr>}
          <tr><th>Source</th><td>{doc.canonical_url ? <a href={doc.canonical_url} target="_blank" rel="noreferrer noopener">{doc.canonical_url}</a> : "local import"}</td></tr>
          <tr><th>Retrieved</th><td>{doc.retrieval_date} · hash <span className="mono">{doc.content_hash.slice(0, 12)}</span></td></tr>
          <tr><th>Licence</th><td className="muted">{doc.license_note}{doc.redistribution_permitted ? "" : " — local use only, not redistributed"}</td></tr>
        </tbody>
      </table>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="small" onClick={() => setRaw(!raw)}>{raw ? "Show structured text" : "Show saved original"}</button>
      </div>
      {raw ? (
        <iframe className="raw" sandbox="" title="Original document" src={`/api/documents/${encodeURIComponent(doc.id)}/raw`} />
      ) : (
        <>
          {doc.chunks.map((c: any) => (
            <div key={c.id} className={`chunk ${c.id === chunkId ? "hl" : ""}`} ref={c.id === chunkId ? hl : undefined}>
              <h4>{c.heading}{c.id === chunkId && <span className="pill info" style={{ marginLeft: 8 }}>cited section</span>}</h4>
              <div className="doctext">{c.text.split("\n").slice(1).map((line: string, i: number) => {
                const m = line.match(/^(WARNING|CAUTION|DANGER):\s*(.*)$/);
                if (m) return <div key={i} className={`warning ${m[1] === "CAUTION" ? "caution" : ""}`}><span className="lvl">{m[1]}</span>{m[2]}</div>;
                return <div key={i}>{line}</div>;
              })}</div>
            </div>
          ))}
          {doc.specs.length > 0 && (
            <details>
              <summary>Extracted specifications ({doc.specs.length})</summary>
              <table className="small"><tbody>{doc.specs.map((s: any) => (
                <tr key={s.id}><td className="spec-value">{s.value_text}</td><td>{s.context}{s.qualifiers.length > 0 && <div className="muted">{s.qualifiers.join(" · ")}</div>}</td></tr>
              ))}</tbody></table>
            </details>
          )}
          {doc.related.length > 0 && (
            <>
              <h3>Referenced procedures</h3>
              <ul>{doc.related.map((r: any, i: number) => (
                <li key={i}>{r.document_id && onOpen
                  ? <a href="#" onClick={(e) => { e.preventDefault(); onOpen(r.document_id); }}>{r.title}</a>
                  : <span>{r.label || r.target} <span className="muted">(not imported)</span></span>}
                  {r.procedure_id && <span className="muted mono"> {r.procedure_id}</span>}</li>
              ))}</ul>
            </>
          )}
          {doc.revisions.length > 1 && (
            <details><summary>Revisions ({doc.revisions.length})</summary>
              <ul>{doc.revisions.map((r: any) => <li key={r.id}>{r.revision || "undated"} — {r.status} <span className="mono muted">{r.content_hash.slice(0, 10)}</span></li>)}</ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}
