import { useState } from "react";
import { api, ATTR_LABELS, type Vehicle } from "../api";
import type { Ctx } from "../App";
import VehicleForm from "../components/VehicleForm";
import { StatusPill } from "../components/common";

export default function Garage({ ctx }: { ctx: Ctx }) {
  const [editing, setEditing] = useState<Vehicle | "new" | null>(ctx.vehicles.length ? null : "new");
  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1>My cars</h1>
        <button className="primary" onClick={() => setEditing("new")}>+ Add a car</button>
      </div>
      {editing && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>{editing === "new" ? "Add a car" : `Edit ${editing.label}`}</h2>
          <VehicleForm vehicle={editing === "new" ? null : editing}
            onSaved={async (v) => { await ctx.reloadVehicles(); ctx.setVehicleId(v.id); setEditing(null); }}
            onCancel={() => setEditing(null)} />
        </div>
      )}
      {ctx.vehicles.map((v) => (
        <div className="card" key={v.id}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>{v.label} {v.id === ctx.vehicleId && <span className="pill info">selected</span>}</h2>
            <div className="row">
              <button className="small" onClick={() => ctx.setVehicleId(v.id)}>Select</button>
              <button className="small" onClick={() => setEditing(v)}>Edit</button>
              <button className="small danger" onClick={async () => {
                if (!confirm(`Delete ${v.label}? Its repair projects are kept but unlinked.`)) return;
                await api.del(`/api/vehicles/${v.id}`); if (ctx.vehicleId === v.id) ctx.setVehicleId(null); ctx.reloadVehicles();
              }}>Delete</button>
            </div>
          </div>
          {v.vin && <p className="mono">VIN {v.vin}</p>}
          <div className="grid3">
            {Object.entries(v.attributes).filter(([, a]) => a.status !== "unknown").map(([k, a]) => (
              <div key={k} className="attr-row" style={{ gridTemplateColumns: "1fr auto" }}>
                <span><span className="muted small">{ATTR_LABELS[k] ?? k}</span><br /><b>{String(a.value)}</b></span>
                <span title={a.source ?? ""}><StatusPill status={a.status} /></span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
