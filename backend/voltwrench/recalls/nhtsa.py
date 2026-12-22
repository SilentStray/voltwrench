"""NHTSA recalls + vPIC adapters (opt-in online; results cached locally for offline use).

Data sent to NHTSA: make, model and model year (recalls) or the VIN (vPIC decode). Nothing else.
"""
from __future__ import annotations

import json
import re

from ..db import get_conn, tx
from ..netguard import guarded_client

# NHTSA model names for Tesla vehicles as used by the recalls API.
NHTSA_MODEL_NAMES = {
    "roadster": "ROADSTER", "model_s": "MODEL S", "model_x": "MODEL X", "model_3": "MODEL 3",
    "model_y": "MODEL Y", "cybertruck": "CYBERTRUCK", "semi": "SEMI",
}


def fetch_recalls(model: str, year: int) -> dict:
    name = NHTSA_MODEL_NAMES.get(model)
    if not name:
        raise ValueError(f"No NHTSA model name for {model!r}")
    with guarded_client("online", timeout=30) as c:
        r = c.get("https://api.nhtsa.gov/recalls/recallsByVehicle",
                  params={"make": "TESLA", "model": name, "modelYear": str(year)})
        r.raise_for_status()
        data = r.json()
    rows = data.get("results") or []
    with tx() as conn:
        for x in rows:
            conn.execute(
                """INSERT OR REPLACE INTO recalls(campaign, make, model, model_year, component, summary, consequence,
                   remedy, report_date, raw, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?, datetime('now'))""",
                (x.get("NHTSACampaignNumber"), "TESLA", model, year, x.get("Component"), x.get("Summary"),
                 x.get("Consequence"), x.get("Remedy"), x.get("ReportReceivedDate"), json.dumps(x)),
            )
    return {"model": model, "year": year, "count": len(rows)}


def cached_recalls(model: str | None = None, year: int | None = None) -> list[dict]:
    q = "SELECT campaign, make, model, model_year, component, summary, consequence, remedy, report_date, fetched_at FROM recalls"
    cond, args = [], []
    if model:
        cond.append("model=?")
        args.append(model)
    if year:
        cond.append("model_year=?")
        args.append(year)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY report_date DESC"
    return [dict(r) for r in get_conn().execute(q, args)]


_W = re.compile(r"[a-z]{4,}")


def match_recalls(question: str, model: str | None, year: int | None) -> list[dict]:
    """Deterministic keyword overlap between the question and cached recall component/summary."""
    if not model:
        return []
    qw = set(_W.findall(question.lower())) - {"with", "from", "that", "this", "have", "when", "what", "does"}
    out = []
    for r in cached_recalls(model, year):
        comp = (r.get("component") or "").lower()
        cw = set(_W.findall(comp + " " + (r.get("summary") or "").lower()[:400]))
        hits = qw & cw
        if hits and (len(hits) >= 2 or any(h in comp for h in hits)):
            out.append({**r, "matched_terms": sorted(hits)})
    return out[:5]


def vpic_decode(vin: str) -> dict:
    with guarded_client("online", timeout=30) as c:
        r = c.get(f"https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}", params={"format": "json"})
        r.raise_for_status()
        res = (r.json().get("Results") or [{}])[0]
    keep = ["Make", "Model", "ModelYear", "PlantCity", "PlantCountry", "PlantState", "Trim", "Series", "BodyClass",
            "DriveType", "ElectrificationLevel", "BatteryType", "BatteryKWh", "EVDriveUnit", "Manufacturer", "ErrorText"]
    return {k: res.get(k) for k in keep if res.get(k) not in (None, "", "Not Applicable")}
