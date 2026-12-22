// Thin typed client for the local VoltWrench API. All requests go to the same origin (localhost).

export type AttrStatus = "verified" | "user_supplied" | "inferred" | "unknown";
export interface Attr { value: any; status: AttrStatus; source?: string | null; note?: string | null }
export interface Vehicle { id: number; label: string; vin: string | null; attributes: Record<string, Attr> }
export interface DocMeta {
  id: string; title: string; source_id: string; publisher: string; authority: string; doc_type: string;
  canonical_url: string | null; revision: string | null; procedure_id: string | null; section_path: string[];
  models: string[]; generations: string[]; drive_side: string | null; license_note?: string;
}
export interface Applicability { verdict: "applies" | "unrestricted" | "uncertain" | "not_applicable" | "referenced"; explanation: string }
export interface Source { sid: string; chunk_id: number; heading: string; excerpt: string; applicability: Applicability; document: DocMeta; injection_flags: string[] }
export interface Statement { text: string; type: string; citations: string[]; weak_support?: boolean; support?: number }
export interface Spec { id: number; chunk_id: number; sid?: string; kind: string; value_text: string; unit: string; qualifiers: string[]; context: string; title?: string; document?: DocMeta; applicability?: Applicability; heading?: string }
export interface AskResponse {
  qa_id: number; question: string; vehicle: string;
  mode: "refused" | "abstained" | "specialist_referral" | "retrieval_only" | "answered";
  risk: { level: number; label: string; triggers: string[]; hazards: string[]; requirements: string[] } | null;
  answer: any; sources: Source[]; specs: Spec[]; warnings: { level: string; text: string; document: string; sid?: string }[];
  recalls: any[]; notes: string[]; validation: any; excluded_not_applicable: { document: string; reason: string }[];
  model: string | null; timing: Record<string, number>; retrieval?: { identifiers: any[]; vector_status: string };
}

async function req<T>(method: string, url: string, body?: any): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.body = JSON.stringify(body); (init.headers as any)["Content-Type"] = "application/json"; }
  const r = await fetch(url, init);
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* ignore */ }
    throw new Error(msg);
  }
  return r.json();
}

export const api = {
  get: <T,>(u: string) => req<T>("GET", u),
  post: <T,>(u: string, b?: any) => req<T>("POST", u, b ?? {}),
  patch: <T,>(u: string, b: any) => req<T>("PATCH", u, b),
  del: <T,>(u: string) => req<T>("DELETE", u),
};

export async function waitTask(id: string, onProgress?: (t: any) => void): Promise<any> {
  for (;;) {
    const t = await api.get<any>(`/api/tasks/${id}`);
    onProgress?.(t);
    if (t.status !== "running") return t;
    await new Promise((r) => setTimeout(r, 1000));
  }
}

export const MODEL_NAMES: Record<string, string> = {
  roadster: "Roadster (2008–2012)", model_s: "Model S", model_x: "Model X", model_3: "Model 3", model_y: "Model Y",
  cybertruck: "Cybertruck", semi: "Semi",
};

export const ATTR_LABELS: Record<string, string> = {
  model: "Model", generation: "Generation / variant", model_year: "Model year", production_date: "Production date",
  facility: "Factory", market: "Market / region", drive_side: "Drive side", trim: "Trim", motor_config: "Motor configuration",
  battery_config: "Battery configuration", battery_chemistry: "Battery chemistry", lv_architecture: "Low-voltage system",
  infotainment_hw: "Infotainment hardware", autopilot_hw: "Autopilot hardware", firmware: "Firmware version",
  retrofits: "Retrofits", component_revisions: "Known component revisions", manufacturer: "Manufacturer",
};
