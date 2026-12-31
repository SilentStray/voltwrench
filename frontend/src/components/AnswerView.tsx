import type { AskResponse, Source } from "../api";
import { ApplicabilityPill, AuthorityPill, RISK_CLASS } from "./common";

const TYPE_LABEL: Record<string, [string, string]> = {
  documented_fact: ["ok", "documented"], documented_spec: ["ok", "documented spec"],
  hypothesis: ["warn", "hypothesis — not confirmed"], general_guidance: ["neutral", "general guidance"],
};

function Cites({ ids, onCite }: { ids: string[]; onCite: (sid: string) => void }) {
  return <>{ids.map((c) => <button key={c} className="cite" onClick={() => onCite(c)} title="Open the cited source">{c}</button>)}</>;
}

export default function AnswerView({ r, onOpenSource }: { r: AskResponse; onOpenSource: (s: Source) => void }) {
  const bySid = Object.fromEntries(r.sources.map((s) => [s.sid, s]));
  const openSid = (sid: string) => bySid[sid] && onOpenSource(bySid[sid]);
  const a = r.answer || {};
  const risk = r.risk;

  return (
    <div>
      {r.mode === "refused" && (
        <div className="banner refused" role="alert">
          <h3>Request declined</h3>
          <p>{a.summary}</p><p><b>Why:</b> {a.reason}</p><p>{a.alternative}</p>
        </div>
      )}

      {risk && r.mode !== "refused" && (
        <div className={`banner ${RISK_CLASS(risk.level)}`}>
          <h3>Risk level {risk.level}: {risk.label}</h3>
          {risk.hazards.length > 0 && <ul>{risk.hazards.map((h) => <li key={h}>{h}</li>)}</ul>}
          {risk.requirements.length > 0 && <><b>Required:</b><ul>{risk.requirements.map((h) => <li key={h}>{h}</li>)}</ul></>}
        </div>
      )}

      {r.mode === "specialist_referral" && (
        <div className="card">
          <h3>Specialist system — no generated instructions</h3>
          <p>{a.summary}</p>
          <ul>{(a.authoritative_procedures || []).map((p: any) => (
            <li key={p.sid}><button className="cite" onClick={() => openSid(p.sid)}>{p.sid}</button> {p.title}
              {p.procedure_id && <span className="mono muted"> ({p.procedure_id})</span>} <ApplicabilityPill a={p.applicability} /></li>
          ))}</ul>
        </div>
      )}

      {(r as any).resolution && (r as any).resolution.status !== "not_applicable_question" && r.mode !== "refused" && r.mode !== "specialist_referral" && (() => {
        const res = (r as any).resolution;
        if (res.status === "verified") return (
          <div className="banner l1">
            <h3>Documented specification (from the manual record)</h3>
            {res.groups.slice(0, 1).map((g: any, i: number) => (
              <div key={i}>
                <div className="row">{g.values.map((v: any, j: number) => <span key={j} className="spec-value" style={{ fontSize: "1.4rem" }}>{g.values.length > 1 ? `Stage ${v.stage}: ` : ""}{v.value}</span>)}</div>
                <div className="small mono" style={{ marginTop: 6 }}>{g.row}</div>
                {g.qualifiers.length > 0 && <div className="small" style={{ color: "var(--warn)" }}>{g.qualifiers.join(" · ")}</div>}
              </div>))}
            <div className="small">Source{res.groups.length > 1 ? "s" : ""}: {res.groups.map((g: any, i: number) => <span key={i}>{g.title} <button className="cite" onClick={() => openSid(g.sid)}>{g.sid}</button> </span>)}</div>
            {res.related?.length > 0 && <div className="small" style={{ marginTop: 6 }}>Related rows with a different destination (not this fastener): {res.related.map((x: any, i: number) => <div key={i} className="mono">{x.value} — {x.row} ({x.title})</div>)}</div>}
          </div>);
        return (
          <div className="banner l3">
            <h3>{res.status === "conflict" ? "The documentation disagrees — no single value is given" : res.status === "ambiguous" ? "Several documented values could match — no single value is given" : "No documented value could be confirmed for the part described"}</h3>
            <ul>{(res.reasons || []).map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>
            {res.groups?.length > 0 && <><b>Candidate rows (not a recommendation):</b>
              {res.groups.map((g: any, i: number) => <div key={i} className="small" style={{ marginTop: 4 }}><span className="mono">{g.values.map((v: any) => v.value).join(" then ")}</span> — <span className="mono">{g.row}</span> ({g.title} <button className="cite" onClick={() => openSid(g.sid)}>{g.sid}</button>)</div>)}</>}
          </div>);
      })()}

      {(r.mode === "answered" || r.mode === "abstained" || r.mode === "retrieval_only") && (
        <div className="card">
          {r.mode === "abstained" && <div className="banner abstained"><h3>Documentation insufficient</h3>
            <p style={{ margin: 0 }}>The imported documentation does not establish an answer. Nothing below is a guess.</p></div>}
          {r.mode === "retrieval_only" && <div className="banner abstained"><h3>Documentation results only</h3>
            <p style={{ margin: 0 }}>No AI summary — review the matching documentation below.</p></div>}
          {a.summary && <p style={{ fontSize: "1.05rem" }}>{a.summary_is_ai && <span className="pill neutral" style={{ marginRight: 6 }} title="Written by the local AI from the cited sources; not a specification">AI summary</span>}{a.summary}</p>}
          {(a.statements || []).map((s: any, i: number) => {
            const [cls, label] = TYPE_LABEL[s.type] ?? ["neutral", s.type];
            return (
              <div className="stmt" key={i}>
                <span className={`pill ${cls} type`}>{label}</span><span className="pill neutral type" title="Wording by the local AI, checked against the cited source; values are shown only from manual records">AI wording</span>
                {s.weak_support && <span className="pill warn type" title="Few words in common with the cited source — check it">check source</span>}
                {s.text}<Cites ids={s.citations || []} onCite={openSid} />
                {(s.specs || []).map((x: any, j: number) => (
                  <div key={j} className="card tight" style={{ margin: "6px 0 0" }}>
                    <span className="spec-value">{x.value}</span>{x.value_group === "sequence" && <span className="pill info" style={{ marginLeft: 6 }}>stage {x.stage}</span>}
                    <span className="small muted"> — manual row ({x.title}) <button className="cite" onClick={() => openSid(x.sid)}>{x.sid}</button></span>
                    <div className="small mono">{x.row}</div>
                    {x.qualifiers?.length > 0 && <div className="small" style={{ color: "var(--warn)" }}>{x.qualifiers.join(" · ")}</div>}
                  </div>))}
              </div>
            );
          })}
          {(a.next_steps || []).length > 0 && <>
            <h3>Suggested next steps <span className="pill neutral">AI suggestion</span></h3>
            <ol>{a.next_steps.map((s: any, i: number) => <li key={i}>{s.text}<Cites ids={s.citations || []} onCite={openSid} /></li>)}</ol>
          </>}
          {(a.missing_information || []).length > 0 && <>
            <h3>Not established by the documentation <span className="pill neutral">AI wording</span></h3>
            <ul>{a.missing_information.map((m: string, i: number) => <li key={i}>{m}</li>)}</ul>
          </>}
        </div>
      )}

      {(r as any).conflicts?.length > 0 && (
        <div className="banner l3">
          <h3>Documentation conflict — check which applies to your fastener</h3>
          {(r as any).conflicts.map((cf: any, i: number) => (
            <div key={i}><b>{cf.fastener}</b>
              <ul>{cf.entries.map((e: any, j: number) => <li key={j}><b className="mono">{e.value}</b> — {e.title} <button className="cite" onClick={() => openSid(e.sid)}>{e.sid}</button><div className="small">{e.context}</div></li>)}</ul>
            </div>))}
        </div>
      )}

      {r.warnings.length > 0 && r.mode !== "refused" && (
        <div className="card">
          <h3>Manufacturer warnings in these procedures (verbatim)</h3>
          {r.warnings.map((w, i) => (
            <div key={i} className={`warning ${w.level === "caution" ? "caution" : ""}`}>
              <span className="lvl">{w.level}</span>{w.text}
              <div className="small muted">{w.document}{w.sid && <button className="cite" onClick={() => openSid(w.sid!)}>{w.sid}</button>}</div>
            </div>
          ))}
        </div>
      )}

      {r.specs.length > 0 && r.mode !== "refused" && (
        <div className="card">
          <h3>Specifications found in the sources</h3>
          <p className="small muted">Exact values as written in the source, with the step they belong to. Confirm the step matches your fastener.</p>
          <table><thead><tr><th>Value</th><th>Context (source step)</th><th>Source</th></tr></thead><tbody>
            {r.specs.slice(0, 30).map((s) => (
              <tr key={s.id}><td className="spec-value">{s.value_text}</td>
                <td>{s.context}{s.qualifiers.length > 0 && <div className="small" style={{ color: "var(--warn)" }}>{s.qualifiers.join(" · ")}</div>}</td>
                <td>{s.sid && <button className="cite" onClick={() => openSid(s.sid!)}>{s.sid}</button>}<div className="small muted">{s.title}</div></td></tr>
            ))}
          </tbody></table>
        </div>
      )}

      {r.recalls.length > 0 && (
        <div className="card">
          <h3>Possibly related recalls (NHTSA, cached)</h3>
          {r.recalls.map((x: any) => <div key={x.campaign} className="stmt"><b className="mono">{x.campaign}</b> {x.component}
            <div className="small">{x.summary}</div><div className="small muted">Matched on: {x.matched_terms.join(", ")}</div></div>)}
        </div>
      )}

      {r.sources.length > 0 && r.mode !== "refused" && (
        <div className="card">
          <h3>Sources</h3>
          {r.sources.map((s) => (
            <div key={s.sid} className="stmt">
              <button className="cite" onClick={() => onOpenSource(s)}>{s.sid}</button>{" "}
              <a href="#" onClick={(e) => { e.preventDefault(); onOpenSource(s); }}><b>{s.document.title}</b></a> — {s.heading}
              <div className="row small" style={{ marginTop: 4 }}><AuthorityPill authority={s.document.authority} /><ApplicabilityPill a={s.applicability} />
                {s.document.procedure_id && <span className="mono muted">{s.document.procedure_id}</span>}
                {s.document.revision && <span className="muted">rev. {s.document.revision}</span>}
                {(s as any).specialist && <span className="pill danger" title="High-voltage, pyrotechnic or refrigerant work: listed for reference, never summarised by the AI">specialist procedure</span>}
                {s.injection_flags.length > 0 && <span className="pill danger" title={s.injection_flags.join(", ")}>contains instruction-like text — withheld from AI</span>}</div>
            </div>
          ))}
        </div>
      )}

      {(r.notes.length > 0 || r.excluded_not_applicable.length > 0) && (
        <div className="card small">
          {r.notes.map((n, i) => <p key={i} style={{ margin: "4px 0" }}>ℹ {n}</p>)}
          {r.excluded_not_applicable.length > 0 && <details><summary>{r.excluded_not_applicable.length} matching document(s) excluded — not for your vehicle</summary>
            <ul>{r.excluded_not_applicable.map((e, i) => <li key={i}>{e.document} — <span className="muted">{e.reason}</span></li>)}</ul></details>}
        </div>
      )}

      {r.validation && (
        <details className="small muted">
          <summary>Answer verification: {r.validation.passed ? "all statements grounded in cited sources" : `${r.validation.removed.length} unsupported statement(s) removed`}</summary>
          <pre className="mono" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(r.validation, null, 2)}</pre>
          <div>Model: {r.model} · timing: {JSON.stringify(r.timing)}</div>
        </details>
      )}
    </div>
  );
}
