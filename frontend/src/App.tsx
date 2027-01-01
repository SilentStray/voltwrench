import { useEffect, useState } from "react";
import { api, type Vehicle } from "./api";
import Diagnose from "./pages/Diagnose";
import Setup from "./pages/Setup";
import Garage from "./pages/Garage";
import Assistant from "./pages/Assistant";
import Repairs from "./pages/Repairs";
import Manuals from "./pages/Manuals";
import Specs from "./pages/Specs";
import Electrical from "./pages/Electrical";
import Parts from "./pages/Parts";
import Alerts from "./pages/Alerts";
import Recalls from "./pages/Recalls";
import Knowledge from "./pages/Knowledge";
import Settings from "./pages/Settings";

const PAGES: [string, string, string][] = [
  ["diagnose", "🔧", "Diagnose a problem"],
  ["assistant", "💬", "Ask the manuals"],
  ["repairs", "📋", "Repair projects"],
  ["garage", "🚗", "My cars"],
  ["sep", "", ""],
  ["manuals", "📖", "Service manuals"],
  ["specs", "🔩", "Specifications"],
  ["electrical", "⚡", "Electrical & wiring"],
  ["parts", "🧩", "Parts & tools"],
  ["alerts", "🚨", "Alerts & bulletins"],
  ["recalls", "⚠️", "Recalls"],
  ["sep2", "", ""],
  ["knowledge", "🗄️", "Knowledge base"],
  ["setup", "⬇️", "Downloads & local AI"],
  ["settings", "⚙️", "Settings"],
];

export interface Ctx {
  vehicles: Vehicle[]; vehicleId: number | null; setVehicleId: (id: number | null) => void;
  reloadVehicles: () => Promise<Vehicle[]>; go: (page: string, arg?: string) => void;
}

function useHash(): [string, string | undefined] {
  const [h, setH] = useState(window.location.hash.slice(1));
  useEffect(() => { const f = () => setH(window.location.hash.slice(1)); window.addEventListener("hashchange", f); return () => window.removeEventListener("hashchange", f); }, []);
  const [page, arg] = h.split("/");
  return [page || "", arg];
}

export default function App() {
  const [page, arg] = useHash();
  const [theme, setTheme] = useState(localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [vehicleId, setVehicleIdState] = useState<number | null>(Number(localStorage.getItem("vehicleId")) || null);
  const [setup, setSetup] = useState<any>(null);

  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem("theme", theme); }, [theme]);
  const reloadVehicles = async () => { const v = await api.get<Vehicle[]>("/api/vehicles"); setVehicles(v); return v; };
  useEffect(() => { reloadVehicles(); api.get<any>("/api/setup").then(setSetup).catch(() => {}); }, []);
  const setVehicleId = (id: number | null) => { setVehicleIdState(id); localStorage.setItem("vehicleId", id ? String(id) : ""); };
  const go = (p: string, a?: string) => { window.location.hash = a ? `${p}/${a}` : p; };

  // First run: no documents or no AI yet -> start on the setup page.
  const current = page || (setup && (setup.documents === 0 || !setup.selected_model) ? "setup" : "diagnose");
  const ctx: Ctx = { vehicles, vehicleId, setVehicleId, reloadVehicles, go };
  const vehicle = vehicles.find((v) => v.id === vehicleId) || null;

  let body;
  switch (current) {
    case "setup": body = <Setup ctx={ctx} />; break;
    case "garage": body = <Garage ctx={ctx} />; break;
    case "assistant": body = <Assistant ctx={ctx} />; break;
    case "repairs": body = <Repairs ctx={ctx} repairId={arg ? Number(arg) : null} />; break;
    case "manuals": body = <Manuals ctx={ctx} docId={arg ? decodeURIComponent(arg) : null} />; break;
    case "specs": body = <Specs ctx={ctx} />; break;
    case "electrical": body = <Electrical ctx={ctx} />; break;
    case "parts": body = <Parts ctx={ctx} />; break;
    case "alerts": body = <Alerts ctx={ctx} />; break;
    case "recalls": body = <Recalls ctx={ctx} />; break;
    case "knowledge": body = <Knowledge />; break;
    case "settings": body = <Settings />; break;
    default: body = <Diagnose ctx={ctx} />;
  }

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <div className="brand">VoltWrench</div>
        <div className="brand-sub">Independent repair research · not affiliated with Tesla</div>
        <div className="nav">
          {PAGES.map(([id, icon, label]) => id.startsWith("sep") ? <div key={id} className="sep" /> : (
            <a key={id} href={`#${id}`} className={current === id ? "active" : ""} aria-current={current === id ? "page" : undefined}>
              <span aria-hidden>{icon}</span>{label}</a>
          ))}
        </div>
      </nav>
      <div className="main">
        <header className="topbar">
          <label htmlFor="veh" style={{ margin: 0 }}>Car</label>
          <select id="veh" value={vehicleId ?? ""} onChange={(e) => setVehicleId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">— no car selected —</option>
            {vehicles.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>
          {vehicle && <span className="muted small">{[vehicle.attributes.model?.value, vehicle.attributes.generation?.value, vehicle.attributes.model_year?.value].filter(Boolean).join(" · ") || "details unknown"}</span>}
          <span className="spacer" />
          {setup && <span className={`pill ${setup.ollama.running ? "ok" : "warn"}`} title="Local AI status">{setup.ollama.running ? "Local AI ready" : "Local AI offline"}</span>}
          <button className="small" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Toggle light or dark theme">
            {theme === "dark" ? "☀ Light" : "🌙 Dark"}</button>
        </header>
        <main className="content">{body}</main>
      </div>
    </div>
  );
}
