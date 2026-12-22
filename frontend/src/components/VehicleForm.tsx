import { useEffect, useState } from "react";
import { api, ATTR_LABELS, type Attr, type Vehicle } from "../api";
import { ErrorText, StatusPill } from "./common";

const PRIMARY = ["model", "generation", "model_year", "drive_side", "market", "trim", "firmware"];
const MORE = ["production_date", "facility", "motor_config", "battery_config", "battery_chemistry",
  "lv_architecture", "infotainment_hw", "autopilot_hw", "retrofits", "component_revisions"];

// Create or edit a vehicle. VIN decoding is local and conservative: decoded values are marked "inferred".
export default function VehicleForm({ vehicle, onSaved, onCancel }: {
  vehicle?: Vehicle | null; onSaved: (v: Vehicle) => void; onCancel?: () => void;
}) {
  const [catalog, setCatalog] = useState<any>(null);
  const [label, setLabel] = useState(vehicle?.label ?? "");
  const [vin, setVin] = useState(vehicle?.vin ?? "");
  const [attrs, setAttrs] = useState<Record<string, Attr>>(vehicle?.attributes ?? {});
  const [vinInfo, setVinInfo] = useState<any>(null);
  const [vpic, setVpic] = useState<any>(null);
  const [online, setOnline] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<any>("/api/catalog").then(setCatalog);
    api.get<any>("/api/health").then((h) => setOnline(h.online_enabled)).catch(() => {});
  }, []);

  const set = (k: string, value: any) =>
    setAttrs((a) => ({ ...a, [k]: { value: value === "" ? null : value, status: value === "" ? "unknown" : "user_supplied", source: "entered by user" } }));
  const val = (k: string) => attrs[k]?.value ?? "";

  async function decode() {
    setErr(null);
    try {
      const d = await api.post<any>("/api/vin/decode", { vin });
      setVinInfo(d);
      if (d.valid_format) {
        setAttrs((a) => {
          const n = { ...a };
          for (const [k, v] of Object.entries<any>(d.attributes)) if (!n[k] || n[k].status === "unknown" || n[k].status === "inferred") n[k] = v;
          return n;
        });
      }
    } catch (e: any) { setErr(e.message); }
  }

  async function lookupVpic() {
    setErr(null);
    if (!confirm("This sends your VIN to NHTSA (vpic.nhtsa.dot.gov), a U.S. government service. Continue?")) return;
    try { setVpic(await api.post<any>("/api/vin/vpic", { vin })); } catch (e: any) { setErr(e.message); }
  }

  async function save() {
    setBusy(true); setErr(null);
    try {
      const body = { label: label || "My car", vin: vin || undefined, attributes: attrs };
      const v = vehicle ? await api.patch<Vehicle>(`/api/vehicles/${vehicle.id}`, { label: body.label, attributes: attrs })
        : await api.post<Vehicle>("/api/vehicles", body);
      onSaved(v);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  const model = val("model");
  const gens = catalog?.catalog.models[model]?.generations ?? [];

  function field(k: string) {
    const a = attrs[k];
    let input;
    if (k === "model") input = (
      <select value={model} onChange={(e) => { set("model", e.target.value); set("generation", ""); }}>
        <option value="">— unknown —</option>
        {catalog && Object.entries<any>(catalog.catalog.models).map(([id, m]) => <option key={id} value={id}>{m.name}</option>)}
      </select>);
    else if (k === "generation") input = (
      <select value={val("generation")} onChange={(e) => set("generation", e.target.value)} disabled={!gens.length}>
        <option value="">— unknown —</option>
        {gens.map((g: any) => <option key={g.id} value={g.id} title={g.basis}>{g.label}</option>)}
      </select>);
    else if (k === "drive_side") input = (
      <select value={val("drive_side")} onChange={(e) => set("drive_side", e.target.value)}>
        <option value="">— unknown —</option><option value="LHD">Left-hand drive</option><option value="RHD">Right-hand drive</option>
      </select>);
    else input = <input value={val(k)} onChange={(e) => set(k, e.target.value)} inputMode={k === "model_year" ? "numeric" : undefined}
      placeholder={k === "market" ? "e.g. North America, Europe, China" : k === "trim" ? "e.g. Performance, Sport Brakes, Standard" : "unknown"} />;
    return (
      <div className="attr-row" key={k}>
        <span>{ATTR_LABELS[k] ?? k}</span>{input}
        <span title={a?.source ?? ""}><StatusPill status={a?.status ?? "unknown"} /></span>
      </div>
    );
  }

  return (
    <div>
      <div className="grid2">
        <div><label>Name for this car</label><input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Red Roadster" /></div>
        <div>
          <label>VIN <span className="hint">optional — 17 characters</span></label>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input value={vin} onChange={(e) => setVin(e.target.value.toUpperCase())} maxLength={17} className="mono" disabled={!!vehicle} aria-label="VIN" />
            {!vehicle && <button onClick={decode} disabled={vin.length < 17}>Decode</button>}
          </div>
        </div>
      </div>
      {vinInfo && (
        <div className="card tight small" style={{ marginTop: 10 }}>
          {vinInfo.valid_format ? <b>VIN decoded locally.</b> : <b className="error">Not a valid VIN.</b>}
          {vinInfo.check_digit_ok === false && <span className="pill warn" style={{ marginLeft: 8 }}>check digit mismatch</span>}
          <ul>{vinInfo.warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul>
          {vinInfo.valid_format && (online
            ? <button className="small" onClick={lookupVpic}>Verify with NHTSA vPIC (online)</button>
            : <span className="muted">Online VIN verification is off (opt-in: set VOLTWRENCH_ONLINE=1).</span>)}
          {vpic && <pre className="mono" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(vpic.result, null, 2)}</pre>}
        </div>
      )}
      <h3>What we know about the car</h3>
      <p className="small muted">Leave anything you're not sure of as unknown — the app never guesses. Model year alone does not decide which parts or procedures fit.</p>
      {PRIMARY.map(field)}
      <details style={{ marginTop: 10 }}><summary>More details (optional)</summary>{MORE.map(field)}</details>
      <ErrorText error={err} />
      <div className="row" style={{ marginTop: 14 }}>
        <button className="primary" onClick={save} disabled={busy}>{vehicle ? "Save changes" : "Save car"}</button>
        {onCancel && <button onClick={onCancel}>Cancel</button>}
      </div>
    </div>
  );
}
